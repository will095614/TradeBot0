/* The words of the app and of the setup window in three languages. English is written where it is shown, and is the
 * key at the same time: tr() finds the same words in the language in use. One line for each:
 *   English | Traditional Chinese, as in Taiwan | Simplified Chinese, as in mainland China
 * {0}, {1} ... stand for what is put in. What follows a # only tells two meanings of one English word apart. */
'use strict';

const LANGUAGES = [['en', 'English'], ['zh-Hant', '繁體中文'], ['zh-Hans', '简体中文']];

const WORDS = `
Aggressive | 積極動能 | 激进动能
Trailing Guard | 移動守衛 | 移动守卫
ORB Breakout | 開盤突破 | 开盘突破
Conservative | 保守反轉 | 保守反转
Session Mean | 均值回歸 | 均值回归
You | 你 | 你
You#seat | 你的席位 | 你的席位

1st | 第 1 名 | 第 1 名
2nd | 第 2 名 | 第 2 名
3rd | 第 3 名 | 第 3 名
4th | 第 4 名 | 第 4 名
5th | 第 5 名 | 第 5 名
6th | 第 6 名 | 第 6 名
just now | 剛剛 | 刚刚
{0} min ago | {0} 分鐘前 | {0} 分钟前
1 hour ago | 1 小時前 | 1 小时前
{0} hours ago | {0} 小時前 | {0} 小时前
1 day ago | 1 天前 | 1 天前
{0} days ago | {0} 天前 | {0} 天前
{0}, {1} | {0} · {1} | {0} · {1}
{0}, {1}, {2} | {0} · {1} · {2} | {0} · {1} · {2}
{0}, {1}. {2} | {0} · {1} · {2} | {0} · {1} · {2}
{0} today | 今天 {0} 次 | 今天 {0} 次
{0} h | {0} 小時 | {0} 小时
{0} h#every | {0}小時 | {0}小时
{0} min | {0} 分鐘 | {0} 分钟
{0} min#candle | {0} 分 | {0} 分
None | 無 | 无
None yet | 尚無 | 暂无
Not yet | 尚無 | 暂无
All | 全部 | 全部
Now | 現在 | 现在
Close | 關閉 | 关闭
Cancel | 取消 | 取消
Back | 返回 | 返回
Try again | 再試一次 | 重试

Arena | 競技場 | 竞技场
News | 新聞 | 新闻
Find | 尋找 | 查找
Market | 盤勢 | 行情
Direction | 方向 | 方向
Main | 主選單 | 主菜单
App controls | 應用程式控制 | 应用控制
Resume quotes | 恢復報價 | 恢复行情
Pause quotes | 暫停報價 | 暂停行情
Show only the chart | 只顯示 K 線 | 只显示 K 线
Show everything | 顯示全部 | 显示全部
Full screen | 全螢幕 | 全屏
Settings | 設定 | 设置
Save and exit | 儲存並離開 | 保存并退出
Generation {0} | 第 {0} 代 | 第 {0} 代
Next within {0} | {0} 內進化 | {0} 内进化
Testing small changes | 正在測試微調 | 正在测试微调
Automatic evolution is off | 自動進化已關閉 | 自动进化已关闭
ETH/USD price chart | ETH/USD 價格圖 | ETH/USD 价格图

No connection | 沒有連線 | 没有连接
Paused, paper trading | 已暫停 · 模擬交易 | 已暂停 · 模拟交易
Live, paper trading | 即時行情 · 模擬交易 | 实时行情 · 模拟交易
No price yet | 尚無價格 | 暂无价格
{0} in 24 hours | 24 小時 {0} | 24 小时 {0}
Bid | 買價 | 买价
Ask | 賣價 | 卖价
Price inside the 24 hour range, {0} to {1} | 價格在 24 小時區間 {0} 到 {1} 之中 | 价格在 24 小时区间 {0} 到 {1} 之中
Your place | 你的名次 | 你的名次
{0} of {1} | {2} / {1} | {2} / {1}
Level with {0} | 與{0}並列 | 与{0}并列
{0} behind {1} | 落後{1} {0} | 落后{1} {0}
{0} ahead of {1} | 領先{1} {0} | 领先{1} {0}
Candle length | K 線週期 | K 线周期
Price scale | 價格刻度 | 价格刻度
Focus | 聚焦 | 聚焦
All orders | 全部委託 | 全部委托
This order | 這筆委託 | 这笔委托
Averages | 均線 | 均线
Average price of the last 9 and 21 candles | 最近 9 根與 21 根 K 線的平均價 | 最近 9 根与 21 根 K 线的平均价
Open#candle | 開 | 开
High | 高 | 高
Low | 低 | 低
Close#candle | 收 | 收
{0} entered at {1} | {0}進場於 {1} | {0}进场于 {1}
Last 24 hours | 最近 24 小時 | 最近 24 小时
Entry | 進場 | 进场
Stop | 停損 | 止损
Target | 停利 | 止盈
Limit | 限價 | 限价
{0}, below view | {0}，在畫面下方 | {0}，在画面下方
{0}, above view | {0}，在畫面上方 | {0}，在画面上方

Market read | 盤勢判讀 | 行情解读
All news | 全部新聞 | 全部新闻
Risk size | 風險倍數 | 风险倍数
Entries blocked | 擋下的進場 | 拦下的进场
Momentum | 動能 | 动能
Below 30 is oversold, above 70 overbought | 低於 30 是超賣，高於 70 是超買 | 低于 30 是超卖，高于 70 是超买
Trend clarity | 趨勢清晰度 | 趋势清晰度
Below the mark the trend bots stay out | 低於刻度時，順勢的機器人不進場 | 低于刻度时，顺势的机器人不进场
Swing size | 波動幅度 | 波动幅度
How far a one minute candle usually moves | 1 分 K 線通常的波動 | 1 分 K 线通常的波动
Leverage used | 已用槓桿 | 已用杠杆
All bots together | 所有機器人合計 | 所有机器人合计
Trades and standings | 成交與排名 | 成交与排名
Panel content | 面板內容 | 面板内容
Trades | 成交 | 成交
Standings | 排名 | 排名
Activity | 活動 | 活动
Export trades as CSV | 將成交匯出成 CSV | 将成交导出为 CSV
CSV files | CSV 檔案 | CSV 文件
{0} trades saved | 已儲存 {0} 筆成交 | 已保存 {0} 笔成交
The trades could not be saved | 成交沒有儲存成功 | 成交没有保存成功
No trades yet. The bots look for a setup each time a candle closes, and that can take hours. | 還沒有成交。機器人在每根 K 線收盤時尋找機會，可能要等幾個小時。 | 还没有成交。机器人在每根 K 线收盘时寻找机会，可能要等几个小时。
Trades in the last hour, five minutes per dot | 最近一小時的成交，每一點是 5 分鐘 | 最近一小时的成交，每一点是 5 分钟
{0}, {1} trades | {0}，{1} 筆成交 | {0}，{1} 笔成交
Seat | 席位 | 席位
Seats | 席位 | 席位
Equity | 權益 | 权益
Return#gain | 報酬 | 收益
Open#result | 未平倉 | 未平仓
Drop | 回撤 | 回撤
Won | 勝率 | 胜率
Sharpe | 夏普 | 夏普
Fitness | 適應度 | 适应度

Opened long {0} | 開多 {0} | 开多 {0}
Opened short {0} | 開空 {0} | 开空 {0}
Closed long {0} | 平多 {0} | 平多 {0}
Closed short {0} | 平空 {0} | 平空 {0}
{1} opened long {0} | {1}開多 {0} | {1}开多 {0}
{1} opened short {0} | {1}開空 {0} | {1}开空 {0}
{1} closed long {0} | {1}平多 {0} | {1}平多 {0}
{1} closed short {0} | {1}平空 {0} | {1}平空 {0}
Open#trade | 持有中 | 持有中
At {0}. {1} | 價格 {0}。{1} | 价格 {0}。{1}
{0} at {1}. {2} | {0}，價格 {1}。{2} | {0}，价格 {1}。{2}
Its rule gave a signal | 規則發出訊號 | 规则发出信号
Its time was up | 持有時間到了 | 持有时间到了
Your order | 你的委託 | 你的委托
You closed it | 你自己平倉 | 你自己平仓
Hit its stop | 觸及停損 | 触及止损
Hit your stop | 觸及停損 | 触及止损
Hit its target | 觸及停利 | 触及止盈
Hit your target | 觸及停利 | 触及止盈
Trailing stop was reached | 觸及移動停損 | 触及移动止损
Stopped after a 15% loss | 虧損達 15%，已停止 | 亏损达 15%，已停止
Ran out of margin | 保證金不足，強制平倉 | 保证金不足，强制平仓

Your seat | 你的席位 | 你的席位
Your details | 你的詳情 | 你的详情
{0} details | {0}的詳情 | {0}的详情
Leave the ranking | 退出排名 | 退出排名
Enter the ranking | 加入排名 | 加入排名
In the ranking | 列入排名 | 列入排名
No rank | 不排名 | 不排名
You are in the ranking | 你已列入排名 | 你已列入排名
You left the ranking | 你已退出排名 | 你已退出排名
Your position and your money stay as they are | 持倉和帳戶都不受影響 | 持仓和账户都不受影响
Join | 加入 | 加入
Join the trading contest with the bots | 加入與機器人的交易比賽 | 加入与机器人的交易比赛
Limit long {0} | 限價做多 {0} | 限价做多 {0}
Limit short {0} | 限價做空 {0} | 限价做空 {0}
Long {0} | 多單 {0} | 多单 {0}
Short {0} | 空單 {0} | 空单 {0}
No position | 沒有持倉 | 没有持仓
Stop {0} | 停損 {0} | 止损 {0}
Target {0} | 停利 {0} | 止盈 {0}
target {0} | 停利 {0} | 止盈 {0}
No stop | 未設停損 | 未设止损
No target | 未設停利 | 未设止盈
no target | 未設停利 | 未设止盈
No target, trails | 移動停損 | 移动止损
Fills when the price falls to {0} | 價格跌到 {0} 時成交 | 价格跌到 {0} 时成交
Fills when the price rises to {0} | 價格漲到 {0} 時成交 | 价格涨到 {0} 时成交
Won {0}% | 勝率 {0}% | 胜率 {0}%
None closed yet | 尚未平倉過 | 尚未平仓过
Worst drop {0}% | 最大回撤 {0}% | 最大回撤 {0}%
Change | 調整 | 调整
Cancel order | 取消委託 | 取消委托
Close#position | 平倉 | 平仓
Short | 做空 | 做空
Long | 做多 | 做多
No price | 沒有價格 | 没有价格

Position | 持倉 | 持仓
Open result | 未實現損益 | 未实现盈亏
Trades won | 勝率 | 胜率
Worst drop | 最大回撤 | 最大回撤
Equity over time | 權益走勢 | 权益走势
{0} of {1}, {2} | {0} · 共 {1} 席 · {2} | {0} · 共 {1} 席 · {2}
{0}x leverage | {0} 倍槓桿 | {0} 倍杠杆
no leverage | 無槓桿 | 无杠杆
Your limits, same as the bots | 你的限制，和機器人一樣 | 你的限制，和机器人一样
Settings, generation {0} | 設定，第 {0} 代 | 设置，第 {0} 代
Trades of this seat | 這個席位的成交 | 这个席位的成交
No trades yet. | 還沒有成交。 | 还没有成交。
Breakout range | 突破區間 | 突破区间
{0} candles | {0} 根 K 線 | {0} 根 K 线
Needs a trend of | 需要的趨勢強度 | 需要的趋势强度
Stop distance | 停損距離 | 止损距离
Stop follows | 停損跟隨 | 止损跟随
{0} ATR behind | 落後 {0} ATR | 落后 {0} ATR
Slow average | 慢速均線 | 慢速均线
Opening range | 開盤區間 | 开盘区间
Reacts at | 反應距離 | 反应距离
{0} ATR from the mean | 離均值 {0} ATR | 离均值 {0} ATR
{0}% of the way back | 回到均值的 {0}% | 回到均值的 {0}%
Looks at moves of | 觀察的時間 | 观察的时间
Reacts to moves of | 反應的幅度 | 反应的幅度
{0} times normal | 平常的 {0} 倍 | 平常的 {0} 倍
Largest position | 最大持倉 | 最大持仓
{0}% of equity | 權益的 {0}% | 权益的 {0}%
Leverage | 槓桿 | 杠杆
Highest leverage | 最高槓桿 | 最高杠杆
Fee per trade | 每筆手續費 | 每笔手续费
Trading stops at | 停止交易的條件 | 停止交易的条件
15% loss | 虧損 15% | 亏损 15%
Positions at once | 同時持倉數 | 同时持仓数
One | 一筆 | 一笔
Starting cash | 起始資金 | 起始资金

You’re in | 正式參賽 | 正式参赛
Six seats, one market. May the best trader win. | 六個席位，同一個市場。願最會交易的人勝出。 | 六个席位，同一个市场。愿最会交易的人胜出。
Your move | 換你出手 | 该你出手
Open your first trade to take the sixth seat. | 開出第一筆交易，坐上第六席。 | 开出第一笔交易，坐上第六席。
Five bots | 五個機器人 | 五个机器人
{0} leads with {1} | {0}以 {1} 領先 | {0}以 {1} 领先
Start with {0} | 起始資金 {0} | 起始资金 {0}
Nothing was changed | 沒有任何變更 | 没有任何更改
You cancelled the limit order | 你取消了限價單 | 你取消了限价单
Nothing was traded | 沒有成交 | 没有成交
Your limit order is waiting | 你的限價單正在等待 | 你的限价单正在等待
Long {0} at {1} | 做多 {0}，價格 {1} | 做多 {0}，价格 {1}
Short {0} at {1} | 做空 {0}，價格 {1} | 做空 {0}，价格 {1}
Your position | 你的持倉 | 你的持仓
Your limit order | 你的限價單 | 你的限价单
Your first trade | 你的第一筆交易 | 你的第一笔交易
New order | 下單 | 下单
Return | 返回 | 返回
It takes you into the ranking | 成交後就進入排名 | 成交后就进入排名
Cash \${0} | 現金 \${0} | 现金 \${0}
{0}, {1}% away | {0} · 距離 {1}% | {0} · 距离 {1}%
Off | 關 | 关
Size | 數量 | 数量
\${0}, {1}% of equity | \${0} · 權益的 {1}% | \${0} · 权益的 {1}%
Size in ETH | ETH 數量 | ETH 数量
Share of your equity | 佔權益的比例 | 占权益的比例
Locks \${0} of cash | 佔用現金 \${0} | 占用现金 \${0}
Stop loss | 停損 | 止损
Take profit | 停利 | 止盈
Price | 價格 | 价格
Your own | 自己設定 | 自己设定
Follows the market | 跟著市價 | 跟随市价
Order type | 委託類型 | 委托类型
Market#order | 市價 | 市价
Trade | 交易 | 交易
Price falls | 看跌 | 看跌
Price rises | 看漲 | 看涨
Long waits until the price falls to {0}, short fills right away | 做多會等價格跌到 {0}，做空會立刻成交 | 做多会等价格跌到 {0}，做空会立刻成交
Short waits until the price rises to {0}, long fills right away | 做空會等價格漲到 {0}，做多會立刻成交 | 做空会等价格涨到 {0}，做多会立刻成交
Fee \${0}. Short fills at {1}, long at {2} | 手續費 \${0}。做空成交在 {1}，做多在 {2} | 手续费 \${0}。做空成交在 {1}，做多在 {2}
Long {0} from {1}, {2} | 多單 {0} · 進場 {1} · {2} | 多单 {0} · 进场 {1} · {2}
Short {0} from {1}, {2} | 空單 {0} · 進場 {1} · {2} | 空单 {0} · 进场 {1} · {2}
Stop loss price | 停損價格 | 止损价格
Take profit price | 停利價格 | 止盈价格
Stop and target saved | 已儲存停損與停利 | 已保存止损与止盈
Save stop and target | 儲存停損與停利 | 保存止损与止盈
At the price now | 以現在的價格 | 以现在的价格
How much to close | 平倉多少 | 平仓多少
Close all, {0} after fees | 全部平倉，扣除手續費後 {0} | 全部平仓，扣除手续费后 {0}
Close {1}%, {0} after fees | 平倉 {1}%，扣除手續費後 {0} | 平仓 {1}%，扣除手续费后 {0}
{0}, arrow keys move it | {0}，可用方向鍵移動 | {0}，可用方向键移动
Drag to move | 拖曳即可移動 | 拖动即可移动
Where you came in | 你的進場價 | 你的进场价

Crypto | 加密貨幣 | 加密货币
Economy | 經濟 | 经济
World | 國際 | 国际
Tech | 科技 | 科技
Filings | 申報 | 公告
Odds | 預測 | 预测
Forums | 論壇 | 论坛
Bullish {0} | 偏多 {0} | 偏多 {0}
Bearish {0} | 偏空 {0} | 偏空 {0}
Neutral {0} | 中性 {0} | 中性 {0}
Stories | 新聞列表 | 新闻列表
Search stories | 搜尋新聞 | 搜索新闻
Sort by | 排序 | 排序
Newest | 最新 | 最新
Impact | 影響 | 影响
Topic | 主題 | 主题
No story matches. Clear the search or choose All. | 沒有符合的新聞。清除搜尋，或選擇「全部」。 | 没有符合的新闻。清除搜索，或选择“全部”。
The first stories arrive about a minute after the start. | 第一批新聞大約在啟動後一分鐘出現。 | 第一批新闻大约在启动后一分钟出现。
Lean | 傾向 | 倾向
Bearish | 偏空 | 偏空
Bullish | 偏多 | 偏多
Urgency | 急迫度 | 紧急度
{0} of 10 | {0} / 10 | {0} / 10
Can wait | 可以等 | 可以等
Act now | 立刻處理 | 立刻处理
Gemini is writing the full article, {0} | Gemini 正在撰寫完整文章，{0} | Gemini 正在撰写完整文章，{0}
Gemini is reading the story, {0} s | Gemini 正在閱讀這則新聞，{0} 秒 | Gemini 正在阅读这则新闻，{0} 秒
For the price of ETH | 對 ETH 價格的影響 | 对 ETH 价格的影响
Up#price | 偏漲 | 偏涨
Down#price | 偏跌 | 偏跌
No effect | 無影響 | 无影响
strong | 影響大 | 影响大
medium | 影響中等 | 影响中等
weak | 影響小 | 影响小
Key points | 重點 | 重点
ETH since then | 發布後 ETH | 发布后 ETH
Original | 閱讀原文 | 阅读原文
Show {0} more | 再顯示 {0} 則 | 再显示 {0} 条
Show less | 收合 | 收起
Gemini can write the full article once a key is added. | 加入金鑰後，Gemini 就能撰寫完整文章。 | 添加密钥后，Gemini 就能撰写完整文章。
Open settings | 開啟設定 | 打开设置
The full article is not available: {0} | 無法取得完整文章：{0} | 无法取得完整文章：{0}
What the bots did since | 之後機器人做了什麼 | 之后机器人做了什么
Market direction | 市場方向 | 市场方向
What weighs | 影響方向的新聞 | 影响方向的新闻
What the bots do | 機器人動態 | 机器人动态
No news in the last hour. Older stories no longer count toward the direction. | 過去一小時沒有新聞。更早的新聞已不計入方向。 | 过去一小时没有新闻。更早的新闻已不计入方向。
Gemini in detail | Gemini 詳細資料 | Gemini 详细信息
Confidence | 信心 | 信心
Both ways | 多空皆可 | 多空皆可
Balanced | 多空平衡 | 多空平衡
No strong news either way. The bots may open longs and shorts at their normal size. | 兩邊都沒有重大新聞。機器人可以用平常的規模做多或做空。 | 两边都没有重大新闻。机器人可以用平常的规模做多或做空。
Long only | 只做多 | 只做多
Leaning up | 偏向上漲 | 偏向上涨
Strong news supports higher prices. The bots open no new shorts until it fades. | 重大新聞支撐價格上漲。在影響消退前，機器人不會開新的空單。 | 重大新闻支撑价格上涨。在影响消退前，机器人不会开新的空单。
Short only | 只做空 | 只做空
Leaning down | 偏向下跌 | 偏向下跌
Strong news weighs on prices. The bots open no new longs until it fades. | 重大新聞壓低價格。在影響消退前，機器人不會開新的多單。 | 重大新闻压低价格。在影响消退前，机器人不会开新的多单。
Nothing new | 不開新倉 | 不开新仓
Stand aside | 先觀望 | 先观望
Severe news. The bots open nothing new until it fades. Open positions keep their stops. | 出現嚴重的新聞。在影響消退前，機器人不開新倉，現有持倉的停損照常有效。 | 出现严重的新闻。在影响消退前，机器人不开新仓，现有持仓的止损照常有效。
Quota reached. Next try in about {0} min | 額度用完了，大約 {0} 分鐘後再試 | 额度用完了，大约 {0} 分钟后再试
The quota of your key is used up | 你的金鑰額度用完了 | 你的密钥额度用完了
Google cannot be reached | 連不上 Google | 连不上 Google
Connected | 已連線 | 已连接
Not connected | 未連線 | 未连接
No key | 沒有金鑰 | 没有密钥
{0} takes no more requests for now, so {1} reads the news | {0} 暫時不接受更多請求，先由 {1} 閱讀新聞 | {0} 暂时不接受更多请求，先由 {1} 阅读新闻
Model | 模型 | 模型
Requests since the start | 啟動後的請求 | 启动后的请求
{0}, {1} failed | {0} 次，{1} 次失敗 | {0} 次，{1} 次失败
{0}, none failed | {0} 次，全部成功 | {0} 次，全部成功
Tokens used | 已用 token | 已用 token
Headlines are sorted by simple rules on this PC. With a free Gemini key they are read in full. | 標題是英文原文，由這台電腦用簡單的規則分類。加入免費的 Gemini 金鑰後，就會讀完全文並用中文呈現。 | 标题是英文原文，由这台电脑用简单的规则分类。添加免费的 Gemini 密钥后，就会读完全文并用中文呈现。
Reading the news | 正在閱讀新聞 | 正在阅读新闻
Read the news again | 重新閱讀新聞 | 重新阅读新闻
Add a key | 加入金鑰 | 添加密钥

Evolution | 進化 | 进化
Evolve automatically | 自動進化 | 自动进化
Each bot tests small changes on past prices and keeps only what holds up | 用過去的價格測試微調，只留下經得起考驗的 | 用过去的价格测试微调，只留下经得起考验的
Every | 每隔 | 每隔
Or earlier, after 1 more closed trade | 或者再平倉 1 筆就提前進行 | 或者再平仓 1 笔就提前进行
Or earlier, after {0} more closed trades | 或者再平倉 {0} 筆就提前進行 | 或者再平仓 {0} 笔就提前进行
Evolve now | 立刻進化 | 立刻进化
Recent generations | 最近的世代 | 最近的世代
None yet in this session. | 這次還沒有。 | 这次还没有。

Close TradeBot0? | 要關閉 TradeBot0 嗎？ | 要关闭 TradeBot0 吗？
Save now and all six seats continue from here next time. | 現在儲存，六個席位下次就會從這裡繼續。 | 现在保存，六个席位下次就会从这里继续。
Save and close | 儲存並關閉 | 保存并关闭
Close without saving | 不儲存就關閉 | 不保存就关闭
Keep running | 繼續執行 | 继续运行
Reset all portfolios? | 要重設所有帳戶嗎？ | 要重置所有账户吗？
You and the five bots go back to $100,000 and open positions close. Evolved settings, trade history and preferences stay. | 你和五個機器人都回到 $100,000，現有的持倉會平掉。進化後的設定、成交紀錄和偏好都會保留。 | 你和五个机器人都回到 $100,000，现有的持仓会平掉。进化后的设置、成交记录和偏好都会保留。
Keep trading | 繼續交易 | 继续交易
Reset portfolios | 重設帳戶 | 重置账户
Delete all local data? | 要刪除所有本機資料嗎？ | 要删除所有本机数据吗？
Your Gemini key, preferences, all six portfolios, the trade history and saved news leave this PC. This cannot be undone. | 你的 Gemini 金鑰、偏好、六個帳戶、成交紀錄和已存的新聞都會從這台電腦消失。這個動作無法復原。 | 你的 Gemini 密钥、偏好、六个账户、成交记录和已存的新闻都会从这台电脑消失。这个操作无法撤销。
Keep my data | 保留我的資料 | 保留我的数据
Delete everything | 全部刪除 | 全部删除
Deleting your data | 正在刪除你的資料 | 正在删除你的数据
This takes a few seconds. | 需要幾秒鐘。 | 需要几秒钟。
Everything was deleted | 已全部刪除 | 已全部删除
Set up again | 重新設定 | 重新设置
Not everything was deleted | 沒有全部刪除 | 没有全部删除
Remove the API key? | 要移除 API 金鑰嗎？ | 要移除 API 密钥吗？
The bots stop reading the news until you add a key again. Everything else stays. | 在你重新加入金鑰前，機器人不會閱讀新聞。其他一切照舊。 | 在你重新添加密钥前，机器人不会阅读新闻。其他一切照旧。
Keep the key | 保留金鑰 | 保留密钥
Remove key | 移除金鑰 | 移除密钥
The connection is gone | 連線中斷了 | 连接中断了
Trading is paused. No bot opens or closes anything, and it goes on by itself as soon as prices are back. | 交易已暫停。機器人不會開倉也不會平倉，價格恢復後會自動繼續。 | 交易已暂停。机器人不会开仓也不会平仓，价格恢复后会自动继续。
Close TradeBot0 | 關閉 TradeBot0 | 关闭 TradeBot0

Appearance | 外觀 | 外观
Background | 背景 | 背景
Light | 淺色 | 浅色
Dark | 深色 | 深色
Auto | 自動 | 自动
For a lit room | 適合明亮的房間 | 适合明亮的房间
Easier on the eyes at night | 晚上看比較舒服 | 晚上看更舒服
Sunrise\u00a0{0}, sunset\u00a0{1} | 日出\u00a0{0}，日落\u00a0{1} | 日出\u00a0{0}，日落\u00a0{1}
Follows the sun | 跟著太陽變化 | 跟随太阳变化
Auto follows the sun over {0}, the city of your Windows time zone | 「自動」依照{0}的日出日落變化，也就是 Windows 時區的城市 | “自动”按照{0}的日出日落变化，也就是 Windows 时区的城市
Auto follows the time zone set in Windows | 「自動」依照 Windows 設定的時區變化 | “自动”按照 Windows 设置的时区变化
Language | 語言 | 语言
Default#language | 英文 · 預設 | 英文 · 默认
Traditional Chinese | 繁體中文 | 繁体中文
Simplified Chinese | 簡體中文 | 简体中文
With a Gemini key, headlines and articles follow too. Without one, headlines stay in English. | 有 Gemini 金鑰時，新聞標題和文章也會跟著切換。沒有金鑰時，標題維持英文原文。 | 有 Gemini 密钥时，新闻标题和文章也会跟着切换。没有密钥时，标题保持英文原文。
Data and legal | 資料與法律 | 数据与法律
Optional. Lets TradeBot0 read the news. Windows encrypts it on this PC | 可以不填。填了 TradeBot0 才能閱讀新聞。Windows 會在這台電腦上加密 | 可以不填。填了 TradeBot0 才能阅读新闻。Windows 会在这台电脑上加密
A key is saved | 已儲存金鑰 | 已保存密钥
Get a free key | 取得免費金鑰 | 获取免费密钥
Paste a key | 貼上金鑰 | 粘贴密钥
Paste | 貼上 | 粘贴
Test | 測試 | 测试
Testing | 測試中 | 测试中
Show the key | 顯示金鑰 | 显示密钥
Hide the key | 隱藏金鑰 | 隐藏密钥
Change#key | 更換 | 更换
It is saved as soon as a test shows that it works | 測試成功後就會儲存 | 测试成功后就会保存
{0} reads the news with it | {0} 正用它閱讀新聞 | {0} 正用它阅读新闻
Windows keeps it encrypted on this PC | Windows 將它加密保存在這台電腦上 | Windows 将它加密保存在这台电脑上
Key saved | 金鑰已儲存 | 密钥已保存
Windows encrypts it on this PC. You can change it later in Settings | Windows 會在這台電腦上加密。之後可以在設定裡更改 | Windows 会在这台电脑上加密。之后可以在设置里更改
Asking Google whether it works | 正在向 Google 確認能不能用 | 正在向 Google 确认能否使用
It works. TradeBot0 can read the news | 可以使用。TradeBot0 能閱讀新聞了 | 可以使用。TradeBot0 能阅读新闻了
Default | 預設 | 默认
The one before | 前一代 | 上一代
Fastest | 最快 | 最快
When its free requests run out, {0} takes over | 免費額度用完時，會改由 {0} 接手 | 免费额度用完时，会改由 {0} 接手
Load articles ahead of time | 提前載入文章 | 提前加载文章
Opens faster, uses more of your Gemini quota | 開啟更快，但會多用你的 Gemini 額度 | 打开更快，但会多用你的 Gemini 额度
Back to $100,000 each. Keeps evolved settings and history | 每個帳戶回到 $100,000，保留進化後的設定和紀錄 | 每个账户回到 $100,000，保留进化后的设置和记录
Reset | 重設 | 重置
Remove | 移除 | 移除
Delete all local data | 刪除所有本機資料 | 删除所有本机数据
Key, settings, portfolios, history and saved news | 金鑰、設定、帳戶、紀錄和已存的新聞 | 密钥、设置、账户、记录和已存的新闻
Delete all | 全部刪除 | 全部删除
Privacy policy | 隱私權政策 | 隐私政策
Terms | 使用條款 | 使用条款
Licenses | 授權 | 许可
Report a problem | 回報問題 | 反馈问题
Version {0} | 版本 {0} | 版本 {0}
This text could not be opened. | 這份文件打不開。 | 这份文件打不开。
Not saved | 沒有儲存 | 没有保存

Find a command | 尋找指令 | 查找命令
Clear the search | 清空搜尋 | 清空搜索
Clear | 清除 | 清除
Recent searches | 最近搜尋 | 最近搜索
What you choose here can be found again in this place. | 選過的指令會留在這裡。 | 选过的指令会留在这里。
No command matches. | 沒有符合的指令。 | 没有符合的命令。
Space | 空白鍵 | 空格
Pause or resume quotes | 暫停或恢復報價 | 暂停或恢复行情
Compete with the bots | 和機器人較量 | 和机器人较量
Go to Arena | 前往競技場 | 前往竞技场
Go to News | 前往新聞 | 前往新闻
Focus on the candles | 聚焦在 K 線 | 聚焦在 K 线
Fit every order on the chart | 圖上顯示全部委託 | 图上显示全部委托
Fit this order on the chart | 圖上顯示這筆委託 | 图上显示这笔委托

First start | 首次啟動 | 首次启动
Next | 下一步 | 下一步
{0} of {1}#step | 第 {0} 步，共 {1} 步 | 第 {0} 步，共 {1} 步
Should the bots read the news? | 要讓機器人讀新聞嗎？ | 要让机器人读新闻吗？
With a Gemini key, TradeBot0 reads the headlines and stops trades that go against strong news. Without one, the bots trade on prices alone. | 有 Gemini 金鑰時，TradeBot0 會閱讀新聞標題，並擋下和重大新聞唱反調的交易。沒有金鑰時，機器人只看價格交易。 | 有 Gemini 密钥时，TradeBot0 会阅读新闻标题，并拦下与重大新闻相反的交易。没有密钥时，机器人只看价格交易。
Gemini API key | Gemini API 金鑰 | Gemini API 密钥
Go on without a key | 不用金鑰，直接繼續 | 不用密钥，直接继续
How should it look? | 想要什麼樣的畫面？ | 想要什么样的画面？
You can change it at any time in Settings. | 隨時可以在設定裡更改。 | 随时可以在设置里更改。
Start trading | 開始交易 | 开始交易
Connecting to live prices | 正在連接即時行情 | 正在连接实时行情
Reading 95 days of prices | 正在讀取 95 天的價格 | 正在读取 95 天的价格
Bringing back your six seats | 正在還原你的六個席位 | 正在恢复你的六个席位

Choose a language | 選擇語言 | 选择语言
TradeBot0 Setup | TradeBot0 安裝程式 | TradeBot0 安装程序
Minimize | 最小化 | 最小化
Five trading bots and you, on live ETH prices with virtual money. | 五個交易機器人和你，用虛擬資金在即時的 ETH 價格上較量。 | 五个交易机器人和你，用虚拟资金在实时的 ETH 价格上较量。
I accept the terms of use | 我接受使用條款 | 我接受使用条款
Read | 閱讀 | 阅读
Accept | 接受 | 接受
Terms of use | 使用條款 | 使用条款
Desktop shortcut | 桌面捷徑 | 桌面快捷方式
The Start menu always gets one | 開始功能表一定會有 | 开始菜单一定会有
Folder | 資料夾 | 文件夹
Change#folder | 變更 | 更改
Choose where to install TradeBot0 | 選擇 TradeBot0 的安裝位置 | 选择 TradeBot0 的安装位置
Saved data | 已存的資料 | 已存的数据
Settings and history from an earlier install | 先前安裝留下的設定和紀錄 | 之前安装留下的设置和记录
Settings and history wait for the next install | 設定和紀錄會留到下次安裝 | 设置和记录会留到下次安装
Key, settings, portfolios and history are deleted | 金鑰、設定、帳戶和紀錄都會刪除 | 密钥、设置、账户和记录都会删除
Keep | 保留 | 保留
Delete | 刪除 | 删除
Install | 安裝 | 安装
Install again | 重新安裝 | 重新安装
Update | 更新 | 更新
Update from {0} to {1} | 從 {0} 更新到 {1} | 从 {0} 更新到 {1}
Version {0} is already here. Installing it again repairs it. | 已經有 {0} 版了。重新安裝可以修復它。 | 已经有 {0} 版了。重新安装可以修复它。
Your session stays | 你的進度會保留 | 你的进度会保留
Portfolios, open positions and history | 帳戶、持倉和紀錄 | 账户、持仓和记录
Your settings stay | 你的設定會保留 | 你的设置会保留
Gemini key and shortcuts | Gemini 金鑰和捷徑 | Gemini 密钥和快捷方式
Gemini key, folder and shortcuts | Gemini 金鑰、資料夾和捷徑 | Gemini 密钥、文件夹和快捷方式
Windows asks once | Windows 會詢問一次 | Windows 会询问一次
The old version was installed for everyone on this PC, so removing it needs your permission | 舊版是為這台電腦的所有人安裝的，移除時需要你的同意 | 旧版是为这台电脑的所有人安装的，移除时需要你的同意
The terms of use changed | 使用條款有更新 | 使用条款有更新
Updating means you accept them | 更新即表示你接受 | 更新即表示你接受
Remove it from this computer | 從這台電腦移除 | 从这台电脑移除
The app and its shortcuts | 應用程式和捷徑 | 应用程序和快捷方式
Everything in its folder | 它的資料夾裡的所有檔案 | 它的文件夹里的所有文件
Remove TradeBot0 | 移除 TradeBot0 | 移除 TradeBot0
Keep it | 先留著 | 先留着
Remove version {0} | 移除 {0} 版 | 移除 {0} 版
Copy the app | 複製應用程式 | 复制应用程序
Replace the app | 更換應用程式 | 更换应用程序
Add shortcuts | 加入捷徑 | 添加快捷方式
Register with Windows | 向 Windows 登錄 | 向 Windows 注册
Remove the app | 移除應用程式 | 移除应用程序
Remove shortcuts | 移除捷徑 | 移除快捷方式
Stopping | 正在停止 | 正在停止
Installing version {0} | 正在安裝 {0} 版 | 正在安装 {0} 版
Installing {0} again | 正在重新安裝 {0} 版 | 正在重新安装 {0} 版
Updating to {0} | 正在更新到 {0} 版 | 正在更新到 {0} 版
Removing TradeBot0 | 正在移除 TradeBot0 | 正在移除 TradeBot0
Ready | 準備好了 | 准备好了
Removed | 已移除 | 已移除
You will find it in the Start menu. | 你可以在開始功能表找到它。 | 你可以在开始菜单找到它。
Version {0}. Your session is where you left it. | {0} 版。你的進度就在上次離開的地方。 | {0} 版。你的进度就在上次离开的地方。
Your settings and history are still here for next time. | 你的設定和紀錄還在，下次可以繼續用。 | 你的设置和记录还在，下次可以继续用。
TradeBot0 is gone from this computer. | TradeBot0 已經從這台電腦移除。 | TradeBot0 已经从这台电脑移除。
Prices connect by themselves | 價格會自動連線 | 价格会自动连接
Nothing to sign up for | 不需要註冊任何帳號 | 不需要注册任何账号
Add a Gemini key if you like | 想要的話，加入 Gemini 金鑰 | 想要的话，添加 Gemini 密钥
Then the bots also react to the news | 機器人就會對新聞做出反應 | 机器人就会对新闻做出反应
Take the sixth seat | 坐上第六席 | 坐上第六席
Trade against the five bots with $100,000 of virtual money | 用 $100,000 虛擬資金和五個機器人較量 | 用 $100,000 虚拟资金和五个机器人较量
Open TradeBot0 | 開啟 TradeBot0 | 打开 TradeBot0
Your session was kept | 你的進度已保留 | 你的进度已保留
The bots go on from where they stopped | 機器人會從上次停下的地方繼續 | 机器人会从上次停下的地方继续
Kept for the next install | 留到下次安裝 | 留到下次安装
Deleted | 已刪除 | 已删除
TradeBot0 is still open | TradeBot0 還開著 | TradeBot0 还开着
Choose Save and close there. The installation starts by itself as soon as it has closed. | 請在它的視窗選擇「儲存並關閉」（Save and close）。關閉後會自動開始安裝。 | 请在它的窗口选择“保存并关闭”（Save and close）。关闭后会自动开始安装。
Choose Save and close there. The update starts by itself as soon as it has closed. | 請在它的視窗選擇「儲存並關閉」（Save and close）。關閉後會自動開始更新。 | 请在它的窗口选择“保存并关闭”（Save and close）。关闭后会自动开始更新。
Choose Save and close there. Removing starts by itself as soon as it has closed. | 請在它的視窗選擇「儲存並關閉」（Save and close）。關閉後會自動開始移除。 | 请在它的窗口选择“保存并关闭”（Save and close）。关闭后会自动开始移除。
Cancel the update | 取消更新 | 取消更新
Windows did not get permission to remove version {0}. Try again and choose Yes when it asks. Your data is safe either way. | Windows 沒有得到移除 {0} 版的許可。請再試一次，並在詢問時選「是」。無論如何，你的資料都很安全。 | Windows 没有得到移除 {0} 版的许可。请再试一次，并在询问时选“是”。无论如何，你的数据都很安全。
This folder cannot be used | 這個資料夾無法使用 | 这个文件夹无法使用
Windows does not let you write there. Choose another folder, then try again. | Windows 不允許你寫入那裡。請選擇其他資料夾，再試一次。 | Windows 不允许你写入那里。请选择其他文件夹，再试一次。
Nothing was installed | 沒有安裝任何東西 | 没有安装任何东西
You stopped the installation, and the files copied so far were removed again. | 你停止了安裝，已經複製的檔案也都移除了。 | 你停止了安装，已经复制的文件也都移除了。
The installation stopped | 安裝中斷了 | 安装中断了
Not all files could be written. Make sure the disk has room and no other program blocks the folder, then try again. | 有些檔案無法寫入。請確認磁碟還有空間，而且沒有其他程式占用這個資料夾，再試一次。 | 有些文件无法写入。请确认磁盘还有空间，而且没有其他程序占用这个文件夹，再试一次。
Some files are still there | 還有一些檔案留著 | 还有一些文件留着
Another program is using them. Close it, then try again. | 有其他程式正在使用它們。請關閉那個程式，再試一次。 | 有其他程序正在使用它们。请关闭那个程序，再试一次。
`;

/* What Python says. It speaks English only, so its words are found again here by heard(), also with a number or a
 * name in them. What is not here, such as a file name, stays as it is. */
const PYTHON_WORDS = `
Loading price history | 正在載入歷史價格 | 正在加载历史价格
Looks for a breakout every {0} min | 每 {0} 分鐘尋找突破 | 每 {0} 分钟寻找突破
Looks for an overreaction every hour | 每小時尋找過度反應 | 每小时寻找过度反应
Looks for a new trend every hour | 每小時尋找新趨勢 | 每小时寻找新趋势
Looks for a setup every {0} min | 每 {0} 分鐘尋找機會 | 每 {0} 分钟寻找机会
Watches \${0} to \${1} every {2} min | 每 {2} 分鐘觀察 \${0} 到 \${1} | 每 {2} 分钟观察 \${0} 到 \${1}
Waits for the range from 13:30 UTC | 等待 13:30 UTC 起的區間 | 等待 13:30 UTC 起的区间
Waits for a stretch from \${0} | 等價格遠離 \${0} | 等价格远离 \${0}
Skipped a signal: {0} | 略過一個訊號：{0} | 跳过一个信号：{0}
prices move sideways | 行情橫盤 | 行情横盘
the hourly trend points the other way | 小時趨勢的方向相反 | 小时趋势的方向相反
the news points the other way | 新聞的方向相反 | 新闻的方向相反
fees would eat too much of it | 手續費會吃掉太多獲利 | 手续费会吃掉太多利润
Opened long {0} ETH at {1} | 開多 {0} ETH，價格 {1} | 开多 {0} ETH，价格 {1}
Opened short {0} ETH at {1} | 開空 {0} ETH，價格 {1} | 开空 {0} ETH，价格 {1}
Closed long {0} ETH at {1}, {2} | 平多 {0} ETH，價格 {1}，{2} | 平多 {0} ETH，价格 {1}，{2}
Closed short {0} ETH at {1}, {2} | 平空 {0} ETH，價格 {1}，{2} | 平空 {0} ETH，价格 {1}，{2}
Wanted to go long, stopped by the news | 想做多，被新聞擋下 | 想做多，被新闻拦下
Wanted to go short, stopped by the news | 想做空，被新聞擋下 | 想做空，被新闻拦下
Better settings for {0} | {0}找到更好的設定 | {0}找到更好的设置
No better settings found, all kept | 沒有找到更好的設定，全部保留 | 没有找到更好的设置，全部保留

Prices are paused. Resume them to trade | 報價已暫停，恢復後才能交易 | 行情已暂停，恢复后才能交易
There is no live price right now | 現在沒有即時價格 | 现在没有实时价格
Close your position first | 請先平掉目前的持倉 | 请先平掉当前的持仓
There is no open position | 目前沒有持倉 | 当前没有持仓
Your seat stopped after a 15% loss. Reset the portfolios to trade again | 你的席位虧損達 15%，已停止。重設帳戶後才能再交易 | 你的席位亏损达 15%，已停止。重置账户后才能再交易
Enter a {0} above zero | 請輸入大於零的{0} | 请输入大于零的{0}
size | 數量 | 数量
leverage | 槓桿 | 杠杆
share | 比例 | 比例
limit price | 限價 | 限价
stop price | 停損價 | 止损价
target price | 停利價 | 止盈价
Leverage goes up to {0}x | 槓桿最高 {0} 倍 | 杠杆最高 {0} 倍
The stop has to be below {0} | 停損必須低於{0} | 止损必须低于{0}
The stop has to be above {0} | 停損必須高於{0} | 止损必须高于{0}
The target has to be below {0} | 停利必須低於{0} | 止盈必须低于{0}
The target has to be above {0} | 停利必須高於{0} | 止盈必须高于{0}
the price now | 現在的價格 | 现在的价格
your entry | 你的進場價 | 你的进场价
One position can hold {0} of your equity at most | 一筆持倉最多佔權益的 {0} | 一笔持仓最多占权益的 {0}
Not enough cash for this size | 現金不夠買這個數量 | 现金不够买这个数量
The order was not accepted. Change it and try again | 委託沒有被接受，請調整後再試 | 委托没有被接受，请调整后再试
The position could not be closed. Try again | 沒有平倉成功，請再試一次 | 没有平仓成功，请再试一次

TradeBot0 did not answer. Try again | TradeBot0 沒有回應，請再試一次 | TradeBot0 没有响应，请再试一次
There is no key to paste. Copy it first | 沒有可以貼上的金鑰，請先複製 | 没有可以粘贴的密钥，请先复制
This does not look like a key from Google | 這看起來不像 Google 的金鑰 | 这看起来不像 Google 的密钥
Google does not accept this key | Google 不接受這把金鑰 | Google 不接受这个密钥
This key has no requests left right now. Try again later | 這把金鑰目前沒有額度了，請稍後再試 | 这个密钥目前没有额度了，请稍后再试
Google is busy right now. Try again in a minute | Google 現在很忙，請一分鐘後再試 | Google 现在很忙，请一分钟后再试
Google answered with an error (HTTP {0}) | Google 回覆錯誤（HTTP {0}） | Google 返回错误（HTTP {0}）
Google cannot be reached. Check your connection | 連不上 Google，請檢查網路 | 连不上 Google，请检查网络
Windows could not encrypt the key, so it was not saved. Try again | Windows 無法加密金鑰，所以沒有儲存。請再試一次 | Windows 无法加密密钥，所以没有保存。请再试一次
The settings could not be saved. Try again | 設定沒有儲存成功，請再試一次 | 设置没有保存成功，请再试一次
This could not be saved. Try again | 沒有儲存成功，請再試一次 | 没有保存成功，请再试一次
The key was removed | 金鑰已移除 | 密钥已移除
The key could not be removed | 金鑰沒有移除成功 | 密钥没有移除成功
All data and the API key are gone from this PC. | 所有資料和 API 金鑰都已從這台電腦刪除。 | 所有数据和 API 密钥都已从这台电脑删除。
Could not delete: {0}. Close any program that uses these files, then try again. | 無法刪除：{0}。請關閉正在使用這些檔案的程式，再試一次。 | 无法删除：{0}。请关闭正在使用这些文件的程序，再试一次。
Could not delete: {0}. Your saved API key may still be on this PC. Close any program that uses these files, then try again. | 無法刪除：{0}。你儲存的 API 金鑰可能還在這台電腦上。請關閉正在使用這些檔案的程式，再試一次。 | 无法删除：{0}。你保存的 API 密钥可能还在这台电脑上。请关闭正在使用这些文件的程序，再试一次。
Windows does not let TradeBot0 write there | Windows 不允許 TradeBot0 寫入那裡 | Windows 不允许 TradeBot0 写入那里
Permission denied | 沒有寫入權限 | 没有写入权限
No space left on device | 磁碟空間不足 | 磁盘空间不足
this story is gone | 這則新聞已經不在了 | 这条新闻已经不在了
Gemini quota reached. Try again in about {0} min | Gemini 額度用完了，大約 {0} 分鐘後再試 | Gemini 额度用完了，大约 {0} 分钟后再试
Gemini gave no usable answer | Gemini 沒有給出可用的回答 | Gemini 没有给出可用的回答

Federal Reserve | 聯準會 | 美联储
European Central Bank | 歐洲央行 | 欧洲央行
St. Louis Fed | 聖路易聯準銀行 | 圣路易斯联储

Taipei | 台北 | 台北
Hong Kong | 香港 | 香港
Macau | 澳門 | 澳门
Shanghai | 上海 | 上海
Urumqi | 烏魯木齊 | 乌鲁木齐
Singapore | 新加坡 | 新加坡
Kuala Lumpur | 吉隆坡 | 吉隆坡
Tokyo | 東京 | 东京
Seoul | 首爾 | 首尔
Bangkok | 曼谷 | 曼谷
Ho Chi Minh | 胡志明市 | 胡志明市
Saigon | 胡志明市 | 胡志明市
Manila | 馬尼拉 | 马尼拉
Jakarta | 雅加達 | 雅加达
Yangon | 仰光 | 仰光
Phnom Penh | 金邊 | 金边
Kolkata | 加爾各答 | 加尔各答
Calcutta | 加爾各答 | 加尔各答
Dubai | 杜拜 | 迪拜
Sydney | 雪梨 | 悉尼
Melbourne | 墨爾本 | 墨尔本
Brisbane | 布里斯本 | 布里斯班
Perth | 伯斯 | 珀斯
Adelaide | 阿得雷德 | 阿德莱德
Auckland | 奧克蘭 | 奥克兰
Honolulu | 檀香山 | 檀香山
Los Angeles | 洛杉磯 | 洛杉矶
Denver | 丹佛 | 丹佛
Phoenix | 鳳凰城 | 菲尼克斯
Chicago | 芝加哥 | 芝加哥
New York | 紐約 | 纽约
Toronto | 多倫多 | 多伦多
Vancouver | 溫哥華 | 温哥华
Sao Paulo | 聖保羅 | 圣保罗
London | 倫敦 | 伦敦
Dublin | 都柏林 | 都柏林
Paris | 巴黎 | 巴黎
Berlin | 柏林 | 柏林
Amsterdam | 阿姆斯特丹 | 阿姆斯特丹
Brussels | 布魯塞爾 | 布鲁塞尔
Madrid | 馬德里 | 马德里
Rome | 羅馬 | 罗马
Vienna | 維也納 | 维也纳
Zurich | 蘇黎世 | 苏黎世
Stockholm | 斯德哥爾摩 | 斯德哥尔摩
Moscow | 莫斯科 | 莫斯科
`;

/* --- Finding them ------------------------------------------------------------------ */

let column = 0; // of the language in use; 0 is English
const rowsOf = (table) => new Map(table.split('\n').filter(Boolean).map((line) => line.split(' | ')).map((row) => [row[0], row]));
const book = rowsOf(WORDS), pythonBook = rowsOf(PYTHON_WORDS), echoes = new Map();
/* The lines with something in them, as patterns that find it: [pattern, line, which value each find is] */
const patterns = [...pythonBook.values()].filter(([text]) => text.includes('{')).map((row) => [new RegExp('^' + row[0].replace(/[\\^$.*+?()[\]|]/g, '\\$&').replace(/\{\d\}/g, '(.+?)') + '$'), row]);

const inEnglish = () => column === 0;
/* Goes on in another language */
function speak(language) { column = Math.max(0, LANGUAGES.findIndex(([id]) => id === language)); echoes.clear(); document.documentElement.lang = LANGUAGES[column][0]; }

/* Puts values into a text. With an element among them it becomes a list of parts for h(). */
function fill(text, values) {
  if (!values.length) return text;
  if (values.some((v) => v && typeof v === 'object')) return text.split(/\{(\d)\}/).map((part, i) => i % 2 ? values[part] : part);
  return text.replace(/\{(\d)\}/g, (_, i) => values[i]);
}
/* These words, which are written in English, in the language in use */
function tr(text, ...values) {
  const row = column && book.get(text);
  if (column && !row) console.error('Not translated: ' + text);
  return fill(row ? row[column] : text.split('#')[0], values);
}
/* The same for what Python says, where only the finished sentence is known */
function heard(text) {
  if (!column || !text) return text;
  if (!echoes.has(text)) {
    if (echoes.size > 400) echoes.clear();
    const known = pythonBook.get(text) || book.get(text);
    let said = known ? known[column] : text;
    if (!known) for (const [pattern, row] of patterns) { const found = pattern.exec(text); if (found) { said = fill(row[column], found.slice(1).map((part) => part.split(', ').map(heard).join('、'))); break; } }
    echoes.set(text, said);
  }
  return echoes.get(text);
}
