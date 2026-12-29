'use strict';
// PaperPass only. No network or browser without --submit-authorized.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const origin = 'https://www.paperpass.com', panel = '/panel/index', reports = '/panel/report';
const compact = s => s.normalize('NFKC').replace(/\s/g,'');
const hash = b => crypto.createHash('sha256').update(b).digest('hex');
const fail = msg => {throw Error(msg)};
const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
function at(p, route) {
  const u=new URL(p.url());
  return u.origin===origin && u.pathname.replace(/\/$/,'')===route;
}
function rowFor(text, title) {
  const records=compact(text).split(/(?=版本(?:免费版|旗舰版)论文标题)/);
  const rows=records.filter(x=>x.startsWith('版本免费版论文标题'+compact(title)+'自建库'));
  if (rows.length>1) fail('同名记录不唯一，须核对提交时间');
  return rows[0]||null;
}
function resultOf(text,title) {
  const row=rowFor(text,title);
  if(!row) return null;
  if(!row.includes('状态已完成'))return null;
  const score=label=>{
    const all=[...row.matchAll(new RegExp(label+'[:]?(\\d{1,3}(?:\\.\\d+)?)%','g'))];
    if(all.length>1 || Number(all[0]?.[1])>100)fail('分值冲突或异常');
    return all.length?Number(all[0][1]):null;
  };
  const similarity=score('查重总体相似度'),aigc=score('AIGC总体疑似度');
  const date=row.match(/提交日期:?(\d{4}-\d\d-\d\d)(\d\d:\d\d:\d\d)/);
  if(similarity===null||!date)fail('缺少查重值或提交日期，人工核对报告');
  return {similarity,aigc,submittedAt:date[1]+' '+date[2]};
}
function verifyOrder(text,title,checks,count) {
  const s=compact(text),name=compact(title);
  if(!checks.length||checks.some(x=>x!==false))fail('存在已勾选或未知服务');
  if(!s.includes('检测类型:免费版(查重+AIGC检测)附加服务:无论文标题:'+name+'论文长度:'+count+'字'))fail('免费版、附加服务、标题或字符数不符');
  if(s.split('所需金额:').length!==2||!s.includes('所需金额:免费确认提交'))fail('未确认免费');
  if(/余额支付|确认支付|验证码|次数已用完|额度不足|扣费|充值后|扫码支付/.test(s))fail('要求付费、验证或额度不足');
}
const body=p=>p.locator('body').innerText({timeout:5500});
const exact=(p,label)=>p.getByText(label,{exact:true}).filter({visible:true});
async function click(p,label){
  const a=exact(p,label);
  if(await a.count()!==1)fail('未找到唯一按钮 '+label);
  await a.click({timeout:7500});
}
async function order(p,title,count){
  if(!at(p,panel))fail('确认页地址不符');
  const check=await p.locator('input[type=checkbox]').evaluateAll(xs=>xs.map(x=>x.checked || x.indeterminate));
  verifyOrder(await body(p),title,check,count);
  if(await p.locator('[role=checkbox][aria-checked=true]').count())fail('存在额外选项');
}
async function guardForm(p){
 const cc=await p.locator('input[type=checkbox]').evaluateAll(xs=>xs.map(x=>({name:x.parentElement.parentElement.textContent.trim().replace(/\s/g,''),label:x.parentElement.textContent.trim(),on:x.checked||x.indeterminate,shown:!!x.parentElement.parentElement.getClientRects().length})));
 if(cc.filter(x=>x.label==='自建库'&&x.shown&&!x.on).length!==1||cc.some(x=>x.on&&(x.shown||!/^降重（3元\/千字，支持中文和英文）$/.test(x.name))))fail('请核实选项');
}
async function upload(p,payload,title,save,dir){
  if(!at(p,panel))fail('未进入本人登录后的提交页');
  const start=compact(await body(p));
  if(!start.includes('免费版(满血版查重+AIGC检测)')||!start.includes('0元/千字')||
     !start.includes('新论文检测')||!start.includes('共0字符'))fail('页面或价格变化，停止上传');
  await guardForm(p);
  const inputs=p.locator('input[type=file]');
  if(await inputs.count()!==1)fail('上传控件不唯一');
  save({stage:'upload_started'});
  await inputs.setInputFiles(payload,{timeout:10000});
  await p.getByText(/解析成功/).first().waitFor({timeout:55000});
  const size=compact(await body(p)).match(/共(\d+)字符/);
  if(!size||!Number(size[1])||!at(p,panel))fail('未确认解析结果');
  const count=Number(size[1]);
  const field=p.locator('input[placeholder*="60字"]');
  if(await field.count()!==1||await field.inputValue()!==title)fail('上传标题与本次编号不符');
  await guardForm(p);
  save({stage:'parsed',characters:count});
  await click(p,'提交检测');
  await exact(p,'确认提交').first().waitFor({timeout:12000});
  await order(p,title,count);
  await p.screenshot({path:path.join(dir,'order.png')});
  save({stage:'verified_free',fee:0,extras:[]});
  return count;
}
async function submit(p,title,count,save){
  await order(p,title,count);
  save({stage:'submission_attempted'});
  await click(p,'确认提交');
  await p.getByText('提交成功',{exact:true}).first().waitFor({timeout:process.env.PAPER_REVIEW_HEADED==='1'?180000:26000});
  save({stage:'submitted'});
}
async function collect(p,title,save,dir,timeout=360000){
  if(at(p,panel) && await exact(p,'安全验证').count())fail('等待本人验证，请先在网站核对状态，勿重投');
  const until=Date.now()+timeout;
  do{
    await p.goto(origin+reports,{waitUntil:'domcontentloaded',timeout:28000});
    if(!at(p,reports))fail('请核对登录状态');
    await p.getByText(title,{exact:true}).first().waitFor({timeout:8000}).catch(()=>{});
    const s=await body(p);
    const row=rowFor(s,title);
    if(row&&/状态(?:失败|检测失败|待付款|待支付)/.test(row))fail('本轮未完成，检查报告列表');
    const scores=resultOf(s,title);
    if(scores){
      save({...scores,stage:'result'});
      const card=p.getByText(title,{exact:true}).filter({visible:true}).first()
        .locator('xpath=ancestor::*[.//*[normalize-space(.)="查重总体相似度"] and .//*[normalize-space(.)="AIGC总体疑似度"]][1]');
      if(await card.count()===1&&await card.getByText('论文标题',{exact:true}).count()===1){
        await card.screenshot({path:path.join(dir,'result.png'),timeout:6500});
        save({screenshot:'result.png'});
      }
      return scores;
    }
    if(Date.now()<until)await wait(13000);
  }while(Date.now()<until);
  fail('仍在等待结果，请查已有记录，不要重投');
}
async function detail(p,dir,state,save){
  const titles=exact(p,state.title);
  const card=titles.locator('xpath=ancestor::*[.//*[normalize-space(.)="查重报告"]][1]');
  if(await titles.count()!==1||await card.count()!==1||await card.getByText('论文标题',{exact:true}).count()!==1)return;
  const link=exact(card,'查重报告');
  if(await link.count()!==1)return;
  const [detail]=await Promise.all([p.waitForEvent('popup',{timeout:12000}),link.click({timeout:6000})]);
  await detail.waitForURL('https://report.paperpass.com/report/**',{timeout:12000});
  await detail.waitForTimeout(4400);
  const close=exact(detail,'关闭');
  if(await close.count()===1)await close.click({timeout:4500});
  const text=compact(await body(detail));
  const score=text.match(/查重总体相似度:?(\d+(?:\.\d+)?)%/);
  if(!score||!text.includes('免费版'))return;
  if(Number(score[1])!==state.similarity){save({stage:'conflict'});return}
  save({detailVerified:true});
  await detail.screenshot({path:path.join(dir,'detail.png')});
  if(!detail.url().startsWith('https://report.paperpass.com/report/')||await exact(detail,'下载').count()!==1)return;
  const [dl]=await Promise.all([detail.waitForEvent('download',{timeout:11000}),click(detail,'下载')]);
  const data=fs.readFileSync(await dl.path());
  const ext=data.subarray(0,5).toString()==='%PDF-'?'pdf':data.subarray(0,4).toString()==='PK\x03\x04'?'zip':null;
  if(!ext)return;
  fs.writeFileSync(path.join(dir,'report.'+ext),data,{flag:'wx'});
  save({report:'report.'+ext,reportSha256:hash(data)});
}
async function main(args){
  if(args.length===3&&args[0]==='--parse'){
    const x=resultOf(fs.readFileSync(args[1],'utf8'),args[2]);
    if(!x)fail('无唯一匹配的已完成免费记录');
    console.log(JSON.stringify(x));return;
  }
  if(args.length!==3||args[0]!=='--submit-authorized'){
    console.log('离线 node paperpass.cjs --parse REPORT_LIST.txt EXACT_TITLE\n已获授权 node paperpass.cjs --submit-authorized FILE.docx NEW_DIR');return;
  }
  const file=fs.realpathSync(args[1]),dir=path.resolve(args[2]);
  if(!/\.docx$/i.test(file)||path.basename(file).startsWith('~$'))fail('仅接受正式 DOCX');
  const buffer=fs.readFileSync(file);
  if(buffer.subarray(0,4).toString()!=='PK\x03\x04'||!buffer.includes(Buffer.from('word/document.xml')))fail('DOCX 结构异常');
  fs.mkdirSync(dir,{mode:0o700});
  const temp=fs.mkdtempSync(path.join(dir,'tmp-'));
  for(const k of ['TEMP','TMP','TMPDIR'])process.env[k]=temp;
  const title='中文论文-'+crypto.randomBytes(6).toString('hex');
  const state={platform:'PaperPass 免费版',title,sha256:hash(buffer),started:new Date().toISOString()};
  const save=patch=>{
    Object.assign(state,patch,{updated:new Date().toISOString()});
    fs.writeFileSync(path.join(dir,'run.json'),JSON.stringify(state,null,2));
    console.log(JSON.stringify(state));
  };
  save({stage:'opening'});
  const {chromium}=require('playwright');
  const b=await chromium.launch({headless:process.env.PAPER_REVIEW_HEADED!=='1',args:['--disable-background-networking','--disable-extensions','--no-first-run']});
  const qr=path.join(dir,'login.png');
  const clearQR=()=>{if(fs.existsSync(qr))fs.unlinkSync(qr)};
  const cli=require('node:readline').createInterface({input:process.stdin,terminal:false});
  const timer=setTimeout(()=>{cli.close();b.close().catch(()=>{})},25*60000);
  try{
    const p=await b.newPage({viewport:{width:1440,height:980},locale:'zh-CN',acceptDownloads:true});
    await p.goto(origin+'/upload',{waitUntil:'domcontentloaded',timeout:35000});
    if(!at(p,'/upload'))fail('入口变化，停止');
    await exact(p,'登录').first().waitFor({timeout:16000});
    await click(p,'登录');
    async function qrCode(){
      await p.waitForURL(origin+'/login**',{timeout:15000});
      await p.waitForTimeout(4800);
      if(!at(p,'/login')||!(await body(p)).includes('微信扫码'))fail('未确认扫码页');
      await p.screenshot({path:qr,clip:{x:535,y:118,width:370,height:455}});
      save({stage:'login_required'});
    }
    await qrCode();
    console.log('status | renew | upload | submit | collect | stop');
    for await(const line of cli){
      const cmd=line.trim();
      if(cmd==='stop')break;
      if(cmd==='renew'&&at(p,'/login')&&state.stage==='login_required'){
        await p.reload({waitUntil:'domcontentloaded'});await qrCode();continue;
      }
      if(at(p,panel)&&state.stage==='login_required'){
        clearQR();
        await p.waitForTimeout(1500);
        await p.screenshot({path:path.join(dir,'selection.png')});
        save({stage:'ready'});
      }
      if(cmd==='upload'&&state.stage==='ready'){
        await upload(p,{name:title+'.docx',buffer,mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'},title,save,dir);
        continue;
      }
      if(cmd==='submit'&&state.stage==='verified_free'){
        if(hash(fs.readFileSync(file))!==state.sha256)fail('本地稿已改变');
        try{await submit(p,title,state.characters,save)}
        catch(e){if(state.stage!=='submission_attempted')throw e;console.log('未确认成功，先由本人完成验证，再用 collect 检查已有报告');continue}
      }
      if((cmd==='collect'||cmd==='submit')&&['submission_attempted','submitted'].includes(state.stage)){
        await collect(p,title,save,dir);
        try{await detail(p,dir,state,save)}catch{console.log('详情或下载未完成，以列表核对为准')}
        if(state.stage==='conflict')fail('详情与列表冲突，停止归因');
        break;
      }
      console.log(state.stage);
    }
  }catch(e){save({error:e.message.split('\n')[0].split('https://')[0].slice(0,125)});throw e}
  finally{clearTimeout(timer);cli.close();clearQR();await b.close()}
}
module.exports={resultOf,verifyOrder,upload,submit,collect,detail};
if(require.main===module)main(process.argv.slice(2)).catch(e=>{console.error(e.message.split('\n')[0].split('https://')[0]);process.exitCode=1});
