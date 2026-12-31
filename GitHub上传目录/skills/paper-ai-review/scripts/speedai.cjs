// SpeedAI file reports. Only --check-site opens the web, without a document.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const url = 'https://speedai.com/aigc-detection';
const modes = {zhiwang:'模拟知网', weipu:'模拟维普', turnitin:'模拟Turnitin'};
const digest = buf => crypto.createHash('sha256').update(buf).digest('hex');

function prepare(file, dir, platform='zhiwang') {
  if (!Object.hasOwn(modes, platform)) throw Error('仅支持文件模拟检测');
  const src = fs.realpathSync(file);
  if (!/\.docx$/i.test(src) || path.basename(src).startsWith('~$') ||
      !fs.statSync(src).isFile() || fs.statSync(src).size > 10 * 1024 * 1024)
    throw Error('请选择 10 MB 以内的正式 DOCX');
  const buf = fs.readFileSync(src);
  if (!buf.subarray(0,4).equals(Buffer.from([80,75,3,4])) ||
      !buf.includes(Buffer.from('word/document.xml'))) throw Error('DOCX 文件结构异常');
  const name = 'review-' + crypto.randomBytes(6).toString('hex') + '.docx';
  const record = {site:'SpeedAI', url, platform, name, sha256:digest(buf), bytes:buf.length,
                  stage:'prepared_only', created:new Date().toISOString()};
  fs.mkdirSync(dir,{mode:0o700});
  const write = (name,data) => fs.writeFileSync(path.join(dir,name),data,{flag:'wx',mode:0o600});
  write(name,buf);
  write('run.json',JSON.stringify(record,null,2));
  return {...record, warning:'仅复制已脱敏的稿件，未清理内容或上传。请在官网核实剩余免费次数和本次费用。'};
}

function readReport(dir, report) {
  const r = JSON.parse(fs.readFileSync(path.join(dir,'run.json'),'utf8'));
  if (r.site !== 'SpeedAI' || !Object.hasOwn(modes,r.platform) ||
      !/^review-[0-9a-f]{12}\.docx$/.test(r.name) ||
      digest(fs.readFileSync(path.join(dir,r.name))) !== r.sha256)
    throw Error('准备记录或文件不匹配');
  if (report?.file_name !== r.name || report.platform !== r.platform ||
      report.status !== 'completed' || !/^r_[\w-]+$/.test(report.id || ''))
    throw Error('请核对报告状态、文件名和模拟平台');
  if (report.free !== true || report.cost !== 0) throw Error('未能确认免费或已产生费用，停止后续检测');
  const rate = report.ai_rate;
  if (!Number.isFinite(rate) || rate < 0 || rate > 1) throw Error('缺少有效的全文 AI 率');
  return {site:r.site, mode:modes[r.platform], sha256:r.sha256, source:'imported_report',
          percent:Number((100*rate).toFixed(8)), free:true};
}

async function checkSite(channel) {
  if (channel && !['msedge','chrome'].includes(channel)) throw Error('不支持的浏览器');
  const {chromium} = require('playwright');
  const browser = await chromium.launch({headless:true, channel});
  try {
    const page = await browser.newPage({locale:'zh-CN',acceptDownloads:false});
    await page.goto(url,{waitUntil:'domcontentloaded',timeout:35000});
    const mode = page.locator('[data-alt="detect-mode-file"]');
    await mode.waitFor({timeout:15000});
    if (page.url().split(/[?#]/)[0] !== url ||
        await mode.getAttribute('aria-pressed') !== 'true' ||
        await page.locator('input[data-alt="detection-file-input"][accept=".docx"]').count() !== 1 ||
        !(await page.locator('[data-alt="detection-submit"]').isVisible()))
      throw Error('无法确认官网文件检测入口，请人工核实');
    const body = await page.locator('body').innerText();
    const rule = body.match(/文件模拟检测每日免费\s*(\d+)\s*次/);
    if (!rule || !body.includes('模拟知网')) throw Error('检测规则变化，请人工核实');
    return {url, mode:'文件检测', advertisedPerDay:Number(rule[1]), remaining:null,
            loginPrompt:await page.locator('[data-alt="workspace-login"]').isVisible(),
            stage:'public_page_only', submitted:false};
  } finally { await browser.close(); }
}

async function main([op,...args]) {
  if (op==='--check-site' && args.length<=1) return checkSite(args[0]);
  if (op==='--prepare' && [2,3].includes(args.length)) return prepare(...args);
  if (op==='--report' && args.length===2)
    return readReport(args[0],JSON.parse(fs.readFileSync(args[1],'utf8')));
  throw Error('speedai.cjs --check-site [msedge|chrome] | --prepare DOCX NEW_DIR [zhiwang|weipu|turnitin] | --report DIR REPORT.json');
}
module.exports={prepare,readReport};
if (require.main===module) main(process.argv.slice(2))
  .then(result=>console.log(JSON.stringify(result)))
  .catch(e=>{console.error(e instanceof SyntaxError?'记录不是有效 JSON':e.message);process.exitCode=1;});
