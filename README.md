# 青石渡口述史巡展

青石渡的馆务从志愿者交来的分轨录音样件编排固定试听节目。甲、乙两室装妥各自室单后可以断开馆务办理试听。收班员用两室末场清单核对实际播放并封存闭展件。原帧的样值用于保真记录，身份取决于录音版本、来源轨和帧位。

## 运行

需要 Python 3.11 标准库。运行完整回归和工作日演示的命令分别为：

```sh
python3 -B check_project.py
python3 -B -m tests.test_workday TestWorkday.test_workday
```

控制台在物化项目时提供 `check_project.py`。完整 unittest 套件在 `tests` 包。工作日演示通过三个真实环回 HTTP 服务和临时 SQLite 库运行，先断言业务结果，再输出 `POINTWISE_SCENARIO`。样例为 `examples/day.json`。回归和演示在断言失败时退出非零。

现场手工调用可以在项目根目录的三个终端分别运行以下命令。每个服务使用独立数据库，重复启动保留业务记录。馆务和室端在同一个本地信任边界内交换原单、装妥回执和末场材料。

```sh
python3 -B -m issue.office_http --db office.sqlite --port 8100
python3 -B -m room.room_http --db room-a.sqlite --room A --office-port 8100 --port 8101
python3 -B -m room.room_http --db room-b.sqlite --room B --office-port 8100 --port 8102
```

## 环回 JSON 接口

JSON 提交使用 POST。只读历史查询多用 GET，路径对应的参数名见下表。正常返回 HTTP 200。错误返回 `error` 及适用的 `room`、`missing` 等明细。HTTP 400 表示输入无效，404 表示找不到资源或实办记录，409 表示业务拒绝或同号冲突，503 表示首次装载时暂时无法核对馆务原单。请求体上限为 4 MiB，整数在 Python JSON 转换允许的范围内精确保留。

| 端点 | 输入 | 正常输出 |
| --- | --- | --- |
| 馆务 `POST /recordings` | `version` 与 `tracks`，后者把来源轨标识映射到非空整数样值数组 | 版本及逐轨帧数 |
| 馆务 `POST /source/frame` | 原帧引用 `version`、`track`、`position` | 原帧引用及 `sample` |
| 馆务 `POST /drafts` | `draft_id`、`room`、`segments`，窗含 `version`、`track`、`start`、`end` | 本室保存的编排 |
| 馆务 `POST /previews` | `draft_id` 和 `capacities`，后者提供 `A` 和 `B` 的非负整数帧数 | `preview_id`、原窗、展开节目及逐室核额 |
| 馆务 `GET /previews?preview_id=…` | 校样号 | 固定校样 |
| 馆务 `POST /releases` | `preview_id` | `release_id`、固定校样和 `orders.A`、`orders.B` |
| 馆务 `GET /releases?release_id=…` | 发行号 | 发行、室单及已核实的 `confirmations` |
| 馆务 `GET /orders?order_id=…` | 室单号 | 权威原室单 |
| 室端 `POST /load` | `order` 为馆务返回的完整本室原单 | `release_id`、`order_id`、`room`、`office_confirmed` |
| 室端 `POST /play` | `order_id`、`request_id` 和原帧引用 `frame` | 原请求号、实际 `sequence` 和带 `sample` 的原帧 |
| 室端 `GET /receipt?order_id=…&request_id=…` | 室单号和实播请求号 | 原首执 |
| 室端 `POST /room-log` | `order_id` 和末场 `request_id` | 绑定室单的末场清单、末序及有序首执 |
| 馆务 `POST /close` | `release_id`、`manifests.A`、`manifests.B` | `book_id`、两份末场清单及逐室 `coverage` |
| 馆务 `GET /books?book_id=…` | 闭展件号 | 固定闭展件 |

## 工作日样例

1. 登记渡口轨 `[7,-3,0]` 和桥头轨 `[7]`。渡口首帧 `x` 与桥头首帧 `w` 都是 7，出处不同。
2. 保存甲室的桥头 `[0,1)`、渡口 `[0,2)`，保存乙室的渡口 `[0,1)`。窗内按帧位递增，空窗或越界整份退回。显式空节目为零帧，未保存的室在校样时报欠项。
3. 以甲 3 帧、乙 1 帧校样，得到甲 `[w,x,y]`、乙 `[x]`，均恰好合格。节目重复项计入各室项数。用这份校样签发两份固定室单，后续改稿可再生成新校样。
4. 甲乙在各自端口装载原单。首次装载逐项核对馆务签发记录、发行和目标室，提交本室库后才向馆务核回。重送原单可以补核。若馆务此时离线，已装单仍有效，返回 `office_confirmed: false`。
5. 断开馆务后，甲依次播放 `y`、`w`，乙播放 `x`。同室单同号同参重送返回原首执，同号改参冲突。拒绝或查首执均不分配实播序号。
6. 分别办理末场，甲末序 2，乙末序 1。末场后的重复导出返回原清单，原首执仍可查询或复领。零实播时末序为 0。
7. 馆务重开后提交两室末场清单。顺序、出处、样值、原单和发行均须对齐。甲实播 `[y,w]`、未播 `[x]`，乙实播 `[x]`、未播为空。同一室重复实播保留逐笔首执，未播项按冻结节目原序保留。重开后按件号复领，同一发行的相同原件重送仍返回该件。
