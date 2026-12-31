# 安装与验证

先检查本目录中的 SKILL.md、scripts、references、依赖清单。将整个 paper-ai-review 目录安装到宿主发现技能的位置。例如 Codex 可放到用户的 $CODEX_HOME/skills/paper-ai-review，未指定 CODEX_HOME 时通常使用 ~/.codex/skills/paper-ai-review。遵循本机安装偏好，已存在同名技能时先检查，切勿静默覆盖。重新加载技能或开启新会话。

## 离线功能

推荐 Python 3.10 或更新版本。请从安装后的本目录运行下列命令，在宿主已允许的隔离环境中准备依赖。将 python 换成该环境的解释器路径。已具备依赖时可跳过安装命令。

~~~sh
python -m pip install -r requirements.txt
python scripts/selftest.py
python scripts/test_review_series.py
~~~

自检临时生成一份虚构的 DOCX，验证段落定位、版本比较、文档审计。系统有 Node.js 时也测试网页文本解析和免费订单校验。自检不打开浏览器，不传输文件。看到 PASS 即为离线检查通过。若宿主不能启动 Python，只能手动阅读和编辑，不能声称已验证脚本。

## 可选在线检测

[SpeedAI 文件检测](references/speedai.md) 可以直接通过官网操作。准备副本和导入已有报告 JSON 只需 Node.js 20+。可选命令 `node scripts/speedai.cjs --check-site` 通过 Playwright 读取公开页面，不登录、不选文件、不提交。
只有确实需要自动访问平台时才准备 Node.js 20+、Playwright 和 Chromium。以下命令需要联网，在安装后的本目录运行，遵循本机缓存和安装位置要求。

~~~sh
npm install --ignore-scripts --no-audit --no-fund
npx playwright install chromium
~~~

已有环境能解析 playwright 且已安装浏览器时可跳过。具体步骤见 [运行与核验](references/operations.md)、[PaperPass](references/paperpass.md)。用户明确同意上传前，不允许执行 --submit-authorized。匿名化必须在送检之前完成，随机文件名不会清理正文和属性。遇到验证由用户操作，勿绕过验证或代购增值服务。网站调整导致自动化不可用时，请用户在官方网页直接导出报告，再走离线流程。

## 试用

在新会话里输入“用 paper-ai-review 做离线自检，告诉我技能路径和检查结果，不要上传任何文件”。确认报告的路径是本次安装目录。
