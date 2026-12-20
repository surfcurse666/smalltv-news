**语言 / Language / Язык:** [Русский](README.md) | [English](README.en.md) | 中文

# SmallTV-Ultra：全球股市行情、多语财经新闻（中/英/俄）、牛熊电子宠物 + 网页控制台

适用于 **GeekMagic SmallTV-Ultra** 原厂固件（`Ultra-V9.0.54`，240×240 IPS 屏幕）的桌面伴侣程序，通过局域网 Wi-Fi 推送画面，无需刷机，无需任何 API 密钥。

## 主要功能

- **全球交易所行情（免密钥）**：
  - **中国与香港（SSE / SZSE / HKEX）**：上证指数（`000001.SS`）、深证成指（`399001.SZ`）、恒生指数（`^HSI`）、阿里巴巴（`9988.HK`）。
  - **美国市场（NYSE / NASDAQ）**：`S&P 500`、`NASDAQ`、`NVDA`、`AAPL`。
  - **加密货币与大宗商品（Binance 24/7 / COMEX）**：`BTC/USD`、`ETH/USD`、`SOL`、`TON`、布伦特原油、黄金。
  - **俄罗斯（MOEX）**：`IMOEX`、`RTSI`、`SBER`、`GAZP`、`CNY/RUB`。
- **2×2 市场看板**（`board.jpg`）：单屏同显 4 个标的迷你走势图，支持切换 `中国/香港`、`美股`、`加密货币`、`MOEX`、`全球综合`。
- **多语言财经新闻**（`news.gif`，高清底图 + 渐显文字卡片与利好/利空标签）：
  - **中文**：新浪财经、新浪国际、华尔街见闻（`▲ 利好` / `▼ 利空` / `● 财经`，微软雅黑渲染）。
  - **英文**：CNBC、MarketWatch。
  - **俄文**：Kommersant、Vedomosti、Lenta、Interfax。
  - **混合模式**：中/英/俄轮播。
- **牛熊股市电子宠物**（`pet.gif`）：
  - 默认自动切换：上涨（`≥ 0%`）显示萌系**牛市公牛**，下跌（`< 0%`）显示**熊市小熊**，也可手动固定角色。
  - 顶部大字显示涨跌幅与**速度（%/时）**，底部显示饱食度、心情、精力以及经验等级系统。
- **本地网页控制台**（`http://127.0.0.1:8000`）：支持 **中文 / EN / RU** 一键切换界面与屏幕语言、实时预览、模式切换、喂食/玩耍/抚摸/睡觉、亮度与夜间模式、自定义消息推送及运行日志。

## 快速开始（Windows）

1. 安装 Python 3.10+（例如 `winget install Python.Python.3.12`）。
2. 在 `config.py` 中修改 `DEVICE_URL` 为你的 SmallTV-Ultra 局域网 IP。
3. 双击运行 **`run.bat`** — 自动创建虚拟环境、安装依赖（`Pillow`、`requests`）并打开控制台 `http://127.0.0.1:8000`。

```powershell
.\run.bat --preview        # 在 output/ 生成所有模式预览图
.\run.bat --preview --mock # 离线模拟数据预览
.\run.bat --check          # 检查设备连接
.\run.bat --once           # 运行单次「新闻 -> 行情」循环
.\run.bat --no-web         # 不启动网页控制台
```
