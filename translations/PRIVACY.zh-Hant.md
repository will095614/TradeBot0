# TradeBot0 隱私權政策

這是方便閱讀的中文譯本。如果與英文版 `PRIVACY.md` 有任何出入，以英文版為準。

**生效日期：** 2026-12-31  
**開發者／發行者：** will095614  
**程式碼與聯絡方式：** https://github.com/will095614/TradeBot0 | https://github.com/will095614/TradeBot0/issues

TradeBot0 是一個在本機執行的 ETH/USD 模擬交易應用程式。它在你自己的裝置上執行，只使用虛擬資金。沒有使用者帳號、不需要登入、沒有分析 SDK、沒有廣告網路，也沒有當機回報的遙測。

## 1. 哪些資料留在你的裝置上

TradeBot0 在模擬過程中產生的一切，都存放在你的裝置上：

- **Windows：** `%APPDATA%\TradeBot0\`（設定、以 Windows DPAPI 加密的 Gemini API 金鑰（可不填）、存有模擬交易、進化紀錄和待續進度的 SQLite 資料庫，以及輪替的記錄檔）。成交紀錄只有在你匯出時才會存成檔案，並存到你選擇的資料夾。語言、背景和 K 線週期等顯示選項也屬於設定。
- **Windows 的視窗快取：** `%LOCALAPPDATA%\TradeBot0\` 存放負責繪製視窗的 Microsoft Edge WebView2 為你的顯示卡編譯好的內容，讓應用程式開啟時更順暢。視窗以私密模式執行：Cookie、瀏覽紀錄和輸入的文字都不會寫到那裡。解除安裝會移除這個資料夾；使用**刪除所有本機資料**後，應用程式關閉時也會移除。
- **Android：** 應用程式的私有儲存空間存放設定、存有模擬交易、進化紀錄和待續進度的 SQLite 資料庫，以及你的 Gemini API 金鑰（可不填）。金鑰以 AES-256-GCM 加密，解密用的密鑰保管在 Android Keystore，任何應用程式都讀不到。成交紀錄只有在你匯出時才會存成檔案，並存到你選擇的位置。雲端備份和裝置轉移都已關閉，應用程式也不寫記錄檔。

TradeBot0 不會讀取你的聯絡人、位置、照片、麥克風、相機或裝置廣告識別碼，也不會從其他應用程式匯入設定或金鑰。自動背景會依照裝置時區的主要城市，在你的裝置上算出日出和日落。它不會詢問位置，也不會送出任何資料。

## 2. 可選填的 Google Gemini API 金鑰

是否輸入 Google Gemini API 金鑰由你決定。沒有金鑰時，AI 新聞分析會待命，五個技術策略仍在本機繼續執行。

如果你選擇輸入金鑰：
- 你的金鑰只存放在本機（Windows 以 DPAPI 加密；Android 以 AES-256-GCM 和 Android Keystore 加密），絕不會傳送給 TradeBot0 開發者，也不會寫入程式碼儲存庫的檔案。
- 應用程式只會把你的金鑰傳送到 Google 的 Gemini API（`https://generativelanguage.googleapis.com`），放在 HTTPS 請求的 `x-goog-api-key` 標頭中，並附上公開的市場新聞（標題、摘要、文章原文，以及含發文者名稱的公開論壇貼文）和目前的 ETH 價格，用來分類、分析市場狀態，以及用你選擇的語言撰寫。儲存金鑰前，會先詢問 Google 金鑰是否可用。只有在你按下**測試**時才會詢問。
- 只有在你按下金鑰旁的**貼上**時，應用程式才會查看你複製的內容，而且只會取用可能是金鑰的文字。
- TradeBot0 **不會**把你的本機餘額、模擬交易或個人資訊傳送給 Gemini。
- 傳送給 Google Gemini 的請求，適用 Google 的 Gemini API 服務條款和隱私權政策。

## 3. 公開的網路請求

為了顯示即時的 ETH/USD 價格和取得公開的市場新聞，TradeBot0 會從你的裝置直接向公開的第三方服務發出 HTTPS／WebSocket 請求：

- **市場報價與歷史 OHLCV：**
  - Binance（`wss://stream.binance.com:9443/ws/...`、`wss://stream.binance.com:443/ws/...`、`https://api.binance.com/api/v3/ticker/24hr` 和 `https://api.binance.com/api/v3/klines`）
  - Kraken（`https://api.kraken.com/0/public/Ticker`、`https://api.kraken.com/0/public/OHLC`）
  - Coinbase（`https://api.exchange.coinbase.com/products/.../ticker`、`/stats`、`/candles`）
- **公開的新聞、總體經濟與市場情緒來源：**
  - Polymarket（`https://gamma-api.polymarket.com/events`）
  - SEC EDGAR（`https://www.sec.gov/cgi-bin/browse-edgar`）
  - 美國聯邦準備理事會（`https://www.federalreserve.gov/feeds/press_all.xml`）
  - 歐洲中央銀行（`https://www.ecb.europa.eu/rss/press.html`）
  - 聖路易聯邦準備銀行（`https://news.research.stlouisfed.org/feed/`）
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
  - 科技新報 TechNews（`https://technews.tw/feed/`）
- **新聞的原文網頁：** 有 Gemini 金鑰時，你閱讀一則新聞，應用程式會開啟發布者網站上的該則網頁；**提前載入文章**開啟時，你一打開新聞頁，也會讀取最新的五則。這項功能預設開啟，可以在**設定 → Gemini** 關閉。應用程式只讀取文字，不使用 Cookie，也不執行網頁程式。和一般瀏覽一樣，發布者會看到你的 IP 位址。
- **連結：** Google AI Studio（`https://aistudio.google.com/apikey`）、TradeBot0 的問題回報頁（`https://github.com/will095614/TradeBot0/issues`）和新聞的原文網頁，只有在你按下按鈕時才會用瀏覽器開啟。

兩個應用程式都不會檢查更新。Android 應用程式在背景時不會發出任何請求。Android 應用程式在 3.0.0 之前的版本會向 GitHub Releases（`https://github.com/will095614/TradeBot0/releases/latest/download/android-manifest.json`）檢查更新，並讀取 TrendForce 的新聞。

和任何直接的網路連線一樣，這些第三方伺服器會收到你的 IP 位址和標準的 HTTP 標頭。TradeBot0 沒有自己的代理伺服器、雲端後端或追蹤伺服器。

## 4. 刪除你的資料

你可以完全掌控自己的本機資料：
- **移除 API 金鑰：** 開啟**設定 → Gemini**，按**移除**。它會立即從儲存空間和記憶體中刪除。
- **刪除所有本機資料：** 在**設定 → 資料與法律**刪除所有本機資料，就會清除你的 API 金鑰、模擬紀錄、資料庫、記錄檔和設定。你匯出到自己資料夾的成交紀錄會留在那裡。
- **從作業系統移除：** 在 Windows 上，解除安裝時選擇刪除已存的資料（或刪除 `%APPDATA%\TradeBot0\`）。在 Android 上，使用**設定 → 應用程式 → TradeBot0 → 儲存空間 → 清除儲存空間**，或直接解除安裝。

## 5. 變更與聯絡方式

如果 TradeBot0 處理資料的方式有所改變，程式碼儲存庫和應用程式中的這份政策都會更新。如有疑問或隱私方面的請求，請到 https://github.com/will095614/TradeBot0/issues 提出。
