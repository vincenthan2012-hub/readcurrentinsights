# 英语时文阅读工作台（本地版）

面向英语教师：抓取最新原文 → 选中后分级 AI 改写 → 高亮词汇 / 双语解释 / 全文译文 / 真实发音 → 编辑并导出独立网页。

## 启动

**macOS**：在 Finder 中双击 **`启动英语阅读工作台.command`**（可建替身/快捷方式到桌面）。首次运行会自动创建 `.venv` 并安装依赖，随后打开浏览器。

**Windows**：双击 **`启动英语阅读工作台.bat`**（可建快捷方式到桌面）。逻辑同上；需已安装 Python 3 并加入 PATH（或已安装 `py` 启动器）。

**命令行**：

```bash
cd english-reading-workbench
pip3 install -r requirements.txt
python3 app.py
```

浏览器打开：**http://127.0.0.1:8765**

可选环境变量：
- `AUTO_REFRESH=0` 关闭后台每 30 分钟的 RSS 增量抓取。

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
