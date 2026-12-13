# 英语时文阅读工作台（本地版）

面向英语教师：抓取最新原文 → 选中后分级 AI 改写 → 高亮词汇 / 双语解释 / 全文译文 / 真实发音 → 编辑并导出独立网页。

## 环境要求

使用前请先在本机安装运行环境（双击启动脚本**不会**自带 Python，只会用系统里已安装的 Python 创建项目内虚拟环境）。

| 项目 | 说明 |
| --- | --- |
| **Python** | **必须**：Python **3.10 或更高**（推荐 3.11 / 3.12）。安装后终端能执行 `python3 --version`（Windows 为 `python` 或 `py -3`）。 |
| **操作系统** | macOS 或 Windows。 |
| **浏览器** | 任意现代浏览器（Chrome、Edge、Safari 等）。 |
| **网络** | 首次启动需联网安装依赖；日常使用需联网抓取 RSS；配置 AI 后需能访问对应 API。 |
| **磁盘** | 约数百 MB（含虚拟环境 `.venv` 与新闻/音频缓存）。 |

**安装 Python**

- macOS：从 [python.org](https://www.python.org/downloads/) 下载安装包，或 `brew install python`。
- Windows：从 [python.org](https://www.python.org/downloads/) 安装，**勾选「Add python.exe to PATH」**；也可使用微软商店版。

验证：

```bash
# macOS / Linux
python3 --version

# Windows（任选其一）
python --version
py -3 --version
```

## 启动

**macOS**：在 Finder 中双击 **`start.command`**（可建替身/快捷方式到桌面）。首次运行会有权限问题，请给脚本添加权限。启动后会在项目目录创建 `.venv` 并 `pip install`，随后自动打开浏览器。

**Windows**：双击 **`start.bat`**（可建快捷方式到桌面）。逻辑同上。

**命令行**：

```bash
cd english-reading-workbench
pip3 install -r requirements.txt
python3 app.py
```

浏览器打开：**http://127.0.0.1:8765**

可选环境变量：

- `AUTO_REFRESH=0` 关闭后台每 30 分钟的 RSS 增量抓取。
- `PORT=9000` 改用其他端口（默认 `8765`）。

### macOS 双击 `start.command` 常见问题

从网盘、微信、浏览器下载解压后，macOS 可能拦截脚本或带上「隔离」标记，可按下面顺序排查。

**1. 提示「无法打开」或「来自身份不明的开发者」**

- 在 Finder 中 **右键** `start.command` → **打开** → 再点 **打开**（仅首次需要）；或  
- **系统设置** → **隐私与安全性** → 若出现该文件的阻止记录，点 **仍要打开**。

**2. 双击后闪退、或提示无法执行**

在「终端」中进入项目目录，去掉下载隔离并确保可执行（把路径换成你本机的项目位置）：

```bash
cd /path/to/english-reading-workbench
xattr -cr start.command
chmod +x start.command
./start.command
```

**3. 提示找不到 `python3`**

说明未安装 Python 或未加入 PATH。请按上文「环境要求」安装后，重新打开终端再双击脚本。

**4. 想绕过脚本、手动启动**

```bash
cd /path/to/english-reading-workbench
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

然后在浏览器访问 **http://127.0.0.1:8765**。

## 配置 AI 改写（关键）

点击页面右上角 **「AI 设置」**，填写：

| 字段 | 说明 | 示例 |
| --- | --- | --- |
| API 地址 | OpenAI 兼容 Base URL（到 `/v1` 即可） | `https://api.deepseek.com/v1` |
| 模型名 | 服务商提供的模型 | `deepseek-chat` |
| 密钥 | 你的 API Key（只保存在本机 `data/config.json`） | `sk-...` |
| 温度 | 可选，默认 0.7 | `0.7` |

支持任何 OpenAI 兼容接口：OpenAI、DeepSeek、智谱、通义、Moonshot、硅基流动、本地 Ollama/vLLM 等。填完可点「测试连接」验证。未配置时自动用规则改写兜底，功能仍可用。

**密钥仅存本地 `data/config.json`，不会写入网页或导出文件。**

## 新闻源

- 英文：NPR（8 个分类 feed），当天更新，feed 标注 **Personal Use**（个人/教学使用，如需商业分发请自行确认授权）。
- 英文/中国视角：**CGTN RSS**（按话题匹配 `subscribe/rss/section/*.xml`）与 NPR。
- 中文：**Google News RSS**（话题关键词，近 7 天）→ 中新网 RSS 兜底。
- BBC / Guardian / NYT 在当前网络不可达；新华网历史 RSS 已停更，均未接入。
- 启动后每 30 分钟静默增量抓取，也可在页面点「刷新最新原文」。

## 发音

使用 Python `edge-tts`（建议 ≥7.4.2）生成真实 mp3；合成失败或播放异常时会自动改用浏览器朗读。页面顶部「朗读音色」下拉列出全部 Edge 英文音色。导出的独立 HTML 因脱离本地服务，仍用浏览器语音合成。

## 数据文件

- `data/news.db`：新闻池（SQLite）
- `data/config.json`：AI 配置（含密钥，注意保管）
- `data/audio/`：TTS 音频缓存

以上文件均为运行时生成，可随时删除重建（新闻会重新抓取）。