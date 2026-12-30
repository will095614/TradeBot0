# TradeBot0 隐私政策

这是方便阅读的中文译本。如果与英文版 `PRIVACY.md` 有任何出入，以英文版为准。

**生效日期：** 2026-12-31  
**开发者／发布者：** will095614  
**代码与联系方式：** https://github.com/will095614/TradeBot0 | https://github.com/will095614/TradeBot0/issues

TradeBot0 是一个在本机运行的 ETH/USD 模拟交易应用。它在你自己的设备上运行，只使用虚拟资金。没有用户账号、不需要登录、没有分析 SDK、没有广告网络，也没有崩溃上报的遥测。

## 1. 哪些数据留在你的设备上

TradeBot0 在模拟过程中产生的一切，都存放在你的设备上：

- **Windows：** `%APPDATA%\TradeBot0\`（设置、以 Windows DPAPI 加密的 Gemini API 密钥（可不填）、存有模拟交易、进化记录和待续进度的 SQLite 数据库，以及轮替的日志文件）。成交记录只有在你导出时才会存成文件，并存到你选择的文件夹。语言、背景和 K 线周期等显示选项也属于设置。
- **Windows 的窗口缓存：** `%LOCALAPPDATA%\TradeBot0\` 存放负责绘制窗口的 Microsoft Edge WebView2 为你的显卡编译好的内容，让应用打开时更流畅。窗口以隐私模式运行：Cookie、浏览记录和输入的文字都不会写到那里。卸载会移除这个文件夹；使用**删除所有本机数据**后，应用关闭时也会移除。
- **Android：** 应用的私有存储空间存放设置、存有模拟交易、进化记录和待续进度的 SQLite 数据库，以及你的 Gemini API 密钥（可不填）。密钥以 AES-256-GCM 加密，解密用的密钥保管在 Android Keystore，任何应用都读不到。成交记录只有在你导出时才会存成文件，并存到你选择的位置。云备份和设备转移都已关闭，应用也不写日志文件。

TradeBot0 不会读取你的联系人、位置、照片、麦克风、相机或设备广告标识符，也不会从其他应用导入设置或密钥。自动背景会按照设备时区的主要城市，在你的设备上算出日出和日落。它不会询问位置，也不会发出任何数据。

## 2. 可选填的 Google Gemini API 密钥

是否输入 Google Gemini API 密钥由你决定。没有密钥时，AI 新闻分析会待命，五个技术策略仍在本机继续运行。

如果你选择输入密钥：
- 你的密钥只存放在本机（Windows 以 DPAPI 加密；Android 以 AES-256-GCM 和 Android Keystore 加密），绝不会发送给 TradeBot0 开发者，也不会写入代码仓库的文件。
- 应用只会把你的密钥发送到 Google 的 Gemini API（`https://generativelanguage.googleapis.com`），放在 HTTPS 请求的 `x-goog-api-key` 标头中，并附上公开的市场新闻（标题、摘要、文章原文，以及含发帖者名称的公开论坛帖子）和当前的 ETH 价格，用来分类、分析市场状态，以及用你选择的语言撰写。保存密钥前，会先询问 Google 密钥是否可用。只有在你按下**测试**时才会询问。
- 只有在你按下密钥旁的**粘贴**时，应用才会查看你复制的内容，而且只会取用可能是密钥的文字。
- TradeBot0 **不会**把你的本机余额、模拟交易或个人信息发送给 Gemini。
- 发送给 Google Gemini 的请求，适用 Google 的 Gemini API 服务条款和隐私政策。

## 3. 公开的网络请求

为了显示实时的 ETH/USD 价格和获取公开的市场新闻，TradeBot0 会从你的设备直接向公开的第三方服务发出 HTTPS／WebSocket 请求：

- **市场报价与历史 OHLCV：**
  - Binance（`wss://stream.binance.com:9443/ws/...`、`wss://stream.binance.com:443/ws/...`、`https://api.binance.com/api/v3/ticker/24hr` 和 `https://api.binance.com/api/v3/klines`）
  - Kraken（`https://api.kraken.com/0/public/Ticker`、`https://api.kraken.com/0/public/OHLC`）
  - Coinbase（`https://api.exchange.coinbase.com/products/.../ticker`、`/stats`、`/candles`）
- **公开的新闻、宏观经济与市场情绪来源：**
  - Polymarket（`https://gamma-api.polymarket.com/events`）
  - SEC EDGAR（`https://www.sec.gov/cgi-bin/browse-edgar`）
  - 美国联邦储备委员会（`https://www.federalreserve.gov/feeds/press_all.xml`）
  - 欧洲中央银行（`https://www.ecb.europa.eu/rss/press.html`）
  - 圣路易斯联邦储备银行（`https://news.research.stlouisfed.org/feed/`）
  - CoinDesk（`https://www.coindesk.com/arc/outboundfeeds/rss/`）
  - Cointelegraph（`https://cointelegraph.com/rss`）
  - Decrypt（`https://decrypt.co/feed`）
  - The Block（`https://www.theblock.co/rss.xml`）
  - ForexLive（`https://www.forexlive.com/feed/news`）
  - FXStreet（`https://www.fxstreet.com/rss/news`）
  - StockTwits（`https://api.stocktwits.com/api/2/streams/symbol/ETH.X.json`、`BTC.X.json`）
  - Al Jazeera（`https://www.aljazeera.com/xml/rss/all.xml`）
  - Breaking Defense（`https://breakingdefense.com/feed/`）
  - The War Zone（`https://www.twz.com/feed`）
  - gCaptain（`https://gcaptain.com/feed/`）
  - Tom's Hardware（`https://www.tomshardware.com/feeds/all`）
  - DigiTimes（`https://www.digitimes.com/rss/daily.xml`）
  - TechNews（`https://technews.tw/feed/`）
- **新闻的原文网页：** 有 Gemini 密钥时，你阅读一条新闻，应用会打开发布者网站上的该条网页；**提前加载文章**开启时，你一打开新闻页，也会读取最新的五条。这项功能默认开启，可以在**设置 → Gemini** 关闭。应用只读取文字，不使用 Cookie，也不运行网页程序。和一般浏览一样，发布者会看到你的 IP 地址。
- **链接：** Google AI Studio（`https://aistudio.google.com/apikey`）、TradeBot0 的问题反馈页（`https://github.com/will095614/TradeBot0/issues`）和新闻的原文网页，只有在你按下按钮时才会用浏览器打开。

两个应用都不会检查更新。Android 应用在后台时不会发出任何请求。Android 应用在 3.0.0 之前的版本会向 GitHub Releases（`https://github.com/will095614/TradeBot0/releases/latest/download/android-manifest.json`）检查更新，并读取 TrendForce 的新闻。

和任何直接的网络连接一样，这些第三方服务器会收到你的 IP 地址和标准的 HTTP 标头。TradeBot0 没有自己的代理服务器、云端后端或跟踪服务器。

## 4. 删除你的数据

你可以完全掌控自己的本机数据：
- **移除 API 密钥：** 打开**设置 → Gemini**，按**移除**。它会立即从存储空间和内存中删除。
- **删除所有本机数据：** 在**设置 → 数据与法律**删除所有本机数据，就会清除你的 API 密钥、模拟记录、数据库、日志和设置。你导出到自己文件夹的成交记录会留在那里。
- **从操作系统移除：** 在 Windows 上，卸载时选择删除已存的数据（或删除 `%APPDATA%\TradeBot0\`）。在 Android 上，使用**设置 → 应用 → TradeBot0 → 存储 → 清除存储空间**，或直接卸载。

## 5. 变更与联系方式

如果 TradeBot0 处理数据的方式有所改变，代码仓库和应用中的这份政策都会更新。如有疑问或隐私方面的请求，请到 https://github.com/will095614/TradeBot0/issues 提出。
