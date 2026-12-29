# 操作与核验

在包含 SKILL.md 的技能目录中定位脚本。把 DOCX、PDF 和检测记录放在单独的工作目录。先检查本机环境，只在需要时安装依赖，遵循用户的安装偏好。以下 PowerShell 示例从技能根目录执行，先将两份示例文件名换成自己的路径。

~~~powershell
$skill = (Get-Location).Path
$work = Join-Path $HOME 'paper-review-work'
New-Item -ItemType Directory -Path "$work\tmp" -Force | Out-Null
$env:TEMP = $env:TMP = $env:TMPDIR = "$work\tmp"
$env:PYTHONIOENCODING = 'utf-8'
$py = 'python'
$node = 'node'
& $py -c "import docx,lxml,pdfplumber"
$base = "$work\原稿.docx"
$doc = "$work\修订一.docx"
$bounds = @('--start','1 引言','--end','参考文献')
& $py "$skill\scripts\audit.py" $doc --base $base @bounds
~~~

标题必须与文件中各自独占一段的文字相符。省略边界时从文首或到文末计数。边界不计入正文。若无合适的边界，设 $bounds = @() 并解释口径。两篇标题不同时分别审计。正文段号从 1 起，包括空段在原文所占的位置。按样式和编号启发式排除标题、独立公式编号。正文只统计主文档顶层段落中的普通文字，未覆盖表格、页眉页脚、脚注与公式内部。逐一复核 paragraphIds。bodyHan 是常用汉字区计数，bodyNonspace 还包含数字、标点、外文等。公式指纹反映 XML，格式调整也可能改变它。数字与方括号引文的数量差异只作提示，需核对每个量和出处。paragraphChanges 按全文非空段落文本对照，列出新旧段号和句首，包含正文边界外的变动。changedAndFlagged 列出改过且可能标红的段号。审计结果含原文片段，限本地使用。检测到修订、图表或域时人工检查原文及渲染结果。

## 现有报告和页面

Node.js 示例使用 $node = 'node'。离线解析网页文本不需要浏览器。在线检测另需 Playwright 和 Chromium，在技能目录或用户批准的独立环境中安装，确保脚本能解析 playwright 模块。默认后台运行。PaperPass 如需真人验证，可以在运行脚本前由用户设置环境变量 PAPER_REVIEW_HEADED=1，在隔离窗口内由本人操作。平台要求验证时不自动答题。

~~~powershell
& $py "$skill\scripts\audit.py" $doc --report "$work\报告.pdf" @bounds
& $node "$skill\scripts\qianbi.cjs" --parse "$work\页面正文.txt"
~~~

解析器仅支持已知的千笔模拟知网全文报告或页面可见文本。核对标题、时间、文稿和报告内容。没有送检清单时 pairing 为 unverified，须独立核对归属。首页分子除以分母与百分数须基本相符。possibleParagraphs 用红色字形和连续 14 个归一化字符匹配，键为 DOCX 段号，值为 PDF 页码。人工检查报告图例和原文，留意跨页、按图例区分疑似片段、短句、版式变化和扫描件。没有匹配不代表零标记。

## 本轮获准后才执行一次

确认用户授权包含向千笔提交这一文件，目标为 https://aigc.qianbixiezuo.com/paper_aigc_check 的中文免费检测。文件名避免个人信息。提交前审查文档中的批注、隐藏文字、修订、嵌入对象和作者属性，必要时先在副本上处理并复核。选择文件即可能上传。以下命令没有批量或循环提交模式。

~~~powershell
$run = "$work\检测一"
& $node "$skill\scripts\qianbi.cjs" --submit-authorized $doc $run
~~~

$run 必须是全新的子目录，父目录已存在。脚本检查页面、记录 SHA-256、打开独立无头浏览器、选取文件、确认文件名、点击“开始免费检测”并等待结果。默认不使用已登录的会话。不要为排错连接用户浏览器或改用屏幕自动化。运行目录中的记录与截图仅作本地核验，可能带订单信息。

- opening 表示打开页面。upload_started 或 submission_attempted 表示可能已传输，不自动重试，先查本轮状态。
- score_only 表示已读到页面分值，结合 score.png、文件名与时间核实。若报告获取失败，保留页面结果，勿额外提交。
- report_saved 表示已下载 PDF。使用下列命令校验。若页面结果和 PDF 不同、文件哈希不符或报告无法读出，停止归因，检查原件。页面变动时只根据实际可见标签修复，勿猜测按钮或调用未公开接口。

~~~powershell
& $py "$skill\scripts\audit.py" $doc --base $base --report "$run\report.pdf" --run "$run\run.json" @bounds
~~~

校验通过时 pairing 为 matched，说明本地清单关联的两份文件哈希及页面分数一致，仍要核对 PDF 内容与检测时间。最后交付的 DOCX 应和通过检测的文件哈希一致。仅改文件名或复制不影响哈希。

## 两轮千笔全文报告的离线对照

有两组 DOCX 与检测目录时，目录内各有 report.pdf 和 run.json。先核实两组确属同一篇的不同版本。用上面的运行环境执行下例，最后一项是可选的停止目标。示例假设用户要求严格低于 10%，未指定时去掉 --below 10。用户另定数值时传入相应阈值。若用户指定“至多”或区间，按用户口径自行判断，不能套用脚本的严格小于结论。

~~~powershell
& $py "$skill\scripts\compare_runs.py" $base "$work\检测一" $doc "$work\检测二" --below 10 | Set-Content -LiteralPath "$work\两稿复核.md" -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw '报告对照失败，先核对文件和检测清单' }
~~~

加 --json 可供程序读取，勿将结果写入技能目录。文章开头不同且缺乏共同长段时先人工核查版本关系。脚本比对两个 DOCX 和两份 PDF 的哈希、清单平台、报告状态和页面分值，校验首页全文字符数及图例。失败时核对原始报告，勿自动另下订单。手工提供的无清单报告仍可用 audit.py --report 分别读取并人工对应。不要编造配对记录。

- 现有模板按红色显著、棕色疑似分开读取。分区字符数之和须与全文显著字符数相符。模板、颜色或版式变化时先人工复核，无法匹配的字段不按零处理。
- 色块按页分开，使用全文顶层正文段落中唯一的连续 14 个归一化字符作候选锚点。匹配长度仅代表可定位的文字范围，不是平台计分字符数。重复短句、页尾片段等可能漏检。保留核查标签仅为提示，仍须核实样式和内容。
- 先对齐唯一且文字相同的段落。只有段落结构和替换块长度均未改变时，才给改写段提供同位置候选。复核前后段意、相邻标题和引用。重排、拆分或合并造成的未对齐段不计作已解决。
- 根据 [两稿复核](second-pass.md) 选择具体修订方法。目标判断使用本稿全文显示值。结果指标冲突时先核实，不用其他平台或区间数据代替。
