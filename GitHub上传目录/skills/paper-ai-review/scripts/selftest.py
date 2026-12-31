"""Offline, synthetic checks. No network, model calls, or real papers."""
from pathlib import Path
import json
import tempfile
import subprocess
import sys
import shutil
import os

from docx import Document
import pdfplumber
from audit import read_doc
from locate_matches import locate
from compare_runs import align

here = Path(__file__).resolve().parent

def check(cond, label):
    if not cond:
        raise RuntimeError(label)

def main():
    with tempfile.TemporaryDirectory(prefix="review-test-") as work:
        a, b = (Path(work)/name for name in ("a.docx","b.docx"))
        doc = Document()
        for line in ["引言", "甲组有五人。", "乙组有六人。", "参考文献"]:
            doc.add_paragraph(line)
        doc.save(a)
        doc.paragraphs[2].runs[0].text = "乙组有七人。"
        doc.save(b)
        meta, paras, _ = read_doc(a,"引言","参考文献")
        check(meta["bodyParagraphs"] == 2 and meta["bodyHan"] == 10, "body")
        hits = locate(paras,[{"excerpt":"五人。乙组"},{"excerpt":"组有"},{"excerpt":"无此句"}])
        check(hits[0]["hits"][0]["paragraphs"] == [2,3], "cross paragraph")
        check([x["status"] for x in hits] == ["candidate","ambiguous","not_found"], "location")
        newer = read_doc(b,"引言","参考文献")[1]
        pair = align({"paragraphs":paras,"layout":["Normal"]*4},{"paragraphs":newer,"layout":["Normal"]*4})
        check(pair[3][0]==3, "alignment")
        result = subprocess.check_output([sys.executable, str(here/"audit.py"), str(b), "--base",str(a)],env={**os.environ,"PYTHONIOENCODING":"utf-8"})
        diff = json.loads(result)
        check(diff["baseSha256"]==meta["sha256"] and diff["paragraphChanges"], "diff")
        if shutil.which("node"):
            test = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const s = require('./speedai.cjs');
const [doc,dir] = process.argv.slice(1);
const rec = s.prepare(doc,dir);
assert.throws(()=>s.prepare(doc,dir));
const report = {id:'r_sample',file_name:rec.name,platform:'zhiwang',status:'completed',
                free:true,cost:0,ai_rate:0.37};
const read = patch => s.readReport(dir,{...report,...patch});
assert.equal(read({}).percent,37);
assert.equal(read({ai_rate:0}).percent,0);
for(const patch of [{cost:1},{free:false},{free:undefined},{platform:'weipu'},
                    {file_name:'other.docx'},{status:'processing'},{ai_rate:null},{ai_rate:37}])
  assert.throws(()=>read(patch));
fs.appendFileSync(require('node:path').join(dir,rec.name),'changed');
assert.throws(()=>read({}));
"""
            subprocess.run(["node","-e",test,str(a),str(Path(work)/"round")],cwd=here,check=True)
            print("PASS: SpeedAI local preparation and synthetic report checks")
    print("PASS: DOCX audit, paragraph matching, two-version comparison")
    if not shutil.which("node"):
        print("SKIP: Node.js optional checks")
        return
    js = r"""
const assert=require('node:assert/strict');
const q=require('./qianbi.cjs'),p=require('./paperpass.cjs');
assert.equal(q.scoreOf('当前 AI 率：0.00%'),0);
assert.equal(q.scoreOf('预计 9%'),null);
assert.throws(()=>q.scoreOf('当前 AI 率：1%\n当前 AI 率：2%'));
const row='版本免费版论文标题样例自建库无状态已完成查重总体相似度3%AIGC总体疑似度4.8%提交日期2026-01-01 12:00:00';
assert.equal(p.resultOf(row,'样例').similarity,3);
assert.equal(p.resultOf(row,'样例').aigc,4.8);
assert.equal(p.resultOf(row,'其他'),null);
const order='检测类型:免费版(查重+AIGC检测)附加服务:无论文标题:样例论文长度:500字所需金额:免费确认提交';
p.verifyOrder(order,'样例',[false,false],500);
assert.throws(()=>p.verifyOrder(order,'样例',[true],500));
assert.throws(()=>p.verifyOrder(order.replace('免费确认','1元确认'),'样例',[false],500));
console.log('PASS: local parsers and order checks');
"""
    subprocess.run(["node","-e",js],cwd=here,check=True)

if __name__=="__main__":
    main()
