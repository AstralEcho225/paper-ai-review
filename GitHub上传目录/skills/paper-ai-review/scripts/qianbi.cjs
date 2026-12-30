// Single-use, headless Qianbi CNKI simulation. Offline by default.
'use strict';
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const url='https://aigc.qianbixiezuo.com/paper_aigc_check';
const sha=data=>crypto.createHash('sha256').update(data).digest('hex');
function scoreOf(text){
  const results=[...text.matchAll(/(?:^|\n)[ \t]*当前[ \t]*AI[ \t]*率[ \t]*[：:]?\s*(\d{1,3}(?:\.\d+)?)\s*[%％]/gi)];
  const values=[...new Set(results.map(match=>Number(match[1])))];
  if(values.length>1 || values.some(n=>n>100))throw Error('当前 AI 率冲突或异常');
  return values.length?values[0]:null;
}
function guard(page){
  if(page.url().split(/[?#]/)[0].replace(/\/$/,'')!==url)throw Error('检测页地址不符');
}
async function detect(page,payload,dir,save){
  const title=page.getByText('AI率检测(模拟知网)',{exact:true});
  const check=async()=>{
    guard(page);
    if(!await title.isVisible())throw Error('未选中模拟知网');
    const dialog=await page.getByRole('dialog').allInnerTexts();
    if(dialog.some(s=>/登录|验证码|扫码|支付|充值|同意协议|次数已用完/.test(s) && !s.includes('毕业全程套餐')))throw Error('需用户处理验证或授权，已停止');
  };
  const button=name=>page.getByRole('button',{name,exact:true});
  await page.addLocatorHandler(button('关闭套餐推荐'),async x=>await x.click());
  await title.waitFor({state:'visible',timeout:20000});
  const promo=page.getByRole('dialog').filter({hasText:'注册就送千字兑换码'});
  const close=promo.getByText('×',{exact:true});
  if(await close.count()===1 && await close.isVisible()){
    await close.click({timeout:3000});
    await promo.waitFor({state:'hidden',timeout:4000});
  }
  await check();
  if(scoreOf(await page.locator('body').innerText())!==null)throw Error('页面已有结果，无法对应文件');
  const [chooser]=await Promise.all([page.waitForEvent('filechooser',{timeout:16000}),button('点击或拖拽上传').click({timeout:14000})]);
  await check();
  save({stage:'upload_started'});
  await chooser.setFiles(payload);
  const start=button('开始免费检测');
  await start.waitFor({state:'visible',timeout:30000});
  await check();
  if(!(await page.locator('body').innerText()).includes(payload.name))throw Error('无法核实已选文件名');
  save({stage:'submission_attempted'});
  await start.click({timeout:12000});
  const stop=Date.now()+180000;
  let seen=null;
  while(Date.now()<stop){
    await page.waitForTimeout(2500);
    await check();
    const body=await page.locator('body').innerText();
    const area=body.split('AI率检测(模拟知网)').at(-1).split('订单号')[0];
    if(/检测失败|今日次数已用完|访问过于频繁|请先登录|请完成验证/.test(area))throw Error('检测未完成，请查看平台提示');
    const score=scoreOf(area);
    if(score===null)continue;
    if(seen!==null&&seen!==score)throw Error('本轮先后显示的实测值不一致');
    if(seen===null){
      seen=score;
      save({stage:'score_only',score,siteTime:area.match(/检测时间\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)/)?.[1]||null});
      await page.screenshot({path:path.join(dir,'score.png')});
    }
    if(!area.includes('全屏查看')||!area.includes('下载检测报告'))continue;
    await page.waitForTimeout(2000);
    await check();
    await page.screenshot({path:path.join(dir,'score.png')});
    const [download]=await Promise.all([
      page.waitForEvent('download',{timeout:30000}),
      page.getByText('下载检测报告',{exact:true}).first().click({timeout:9000})
    ]);
    const pdf=path.join(dir,'report.pdf');
    const bytes=fs.readFileSync(await download.path());
    if(bytes.subarray(0,5).toString()!=='%PDF-')throw Error('未取得有效 PDF');
    fs.writeFileSync(pdf,bytes,{flag:'wx'});
    save({stage:'report_saved',reportSha256:sha(bytes)});
    return;
  }
  throw Error(seen===null?'等待超时，请核对订单后再决定是否重试':'已出分，未取到完整报告');
}
async function main(args){
  if(args.length===2 && args[0]==='--parse'){
    const score=scoreOf(fs.readFileSync(args[1],'utf8'));
    if(score===null)throw Error('未找到当前 AI 率');
    console.log(JSON.stringify({score}));return;
  }
  if(args.length!==3||args[0]!=='--submit-authorized'){
    console.log('离线读取页面文本: node qianbi.cjs --parse FILE.txt\n获准后单次上传: node qianbi.cjs --submit-authorized FILE.docx NEW_RUN_DIR');return;
  }
  const file=fs.realpathSync(args[1]),dir=path.resolve(args[2]);
  if(!/\.docx$/i.test(file)||path.basename(file).startsWith('~$'))throw Error('请选择正式的 DOCX 文件');
  const buffer=fs.readFileSync(file);
  if(buffer.subarray(0,2).toString()!=='PK')throw Error('DOCX 文件头异常');
  fs.mkdirSync(dir,{mode:0o700});
  const temp=fs.mkdtempSync(path.join(dir,'tmp-'));
  for(const k of ['TEMP','TMP','TMPDIR'])process.env[k]=temp;
  const state={platform:'千笔模拟知网',url,file:path.basename(file),sha256:sha(buffer),started:new Date().toISOString()};
  const save=patch=>{
    Object.assign(state,patch,{updated:new Date().toISOString()});
    fs.writeFileSync(path.join(dir,'run.json'),JSON.stringify(state,null,2));
  };
  save({stage:'opening'});
  let browser;
  try{
    const {chromium}=require('playwright');
    browser=await chromium.launch({headless:process.env.PAPER_REVIEW_HEADED!=='1',args:['--disable-extensions','--disable-background-networking','--no-first-run']});
    const page=await browser.newPage({viewport:{width:1600,height:1060},locale:'zh-CN',acceptDownloads:true});
    for(let i=0;i<2;i++){
      try{await page.goto(url,{waitUntil:'domcontentloaded',timeout:35000});break}
      catch(err){if(i===1)throw err}
    }
    await detect(page,{name:'review-'+crypto.randomBytes(6).toString('hex')+'.docx',buffer,mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'},dir,save);
  }catch(e){save({error:e.message.slice(0,360)});throw e}
  finally{if(browser)await browser.close();console.log(JSON.stringify(state))}
}
module.exports={scoreOf,detect,main};
if(require.main===module)main(process.argv.slice(2)).catch(e=>{console.error(e.message);process.exitCode=1});
