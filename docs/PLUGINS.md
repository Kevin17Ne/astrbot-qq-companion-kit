# 插件清单

## 人格与对话
| 插件 | 说明 |
|---|---|
| `rules` | 注入 identity / rules（行为规则） |
| `prefs` | 注入 prefs.md（主人提过的要求） |
| `self_stmt` | 5 句自我陈述，每轮注入，防人格漂移 |
| `merge_messages` | 判断"他说完没有"，说完立刻回、没说完等；含二次确认 |
| `split_reply` | 按句子拆成多条发，去掉句末句号 |
| `think_ctl` | 判断是否需要"认真想"（省钱） |
| `silence` | 允许不回：收尾话可静默；拦掉误发的工具名 |
| `no_send_tool` | 禁用内置分条发送（会刷屏） |
| `persona_eval` | 每周人格一致性评测（发 QQ） |

## 记忆
| 插件 | 说明 |
|---|---|
| `memory_notes` | 三层记忆 + 半衰期 + 检索打分 + 印象 |
| `rolling_summary` | 对话滚动摘要 |
| `consolidate` | 凌晨把当天记忆合成印象 |
| `reminisce` | 偶尔"突然想起以前的事" |
| `promise` | 承诺板：答应的事追踪 |

## 状态
| 插件 | 说明 |
|---|---|
| `mood` | 6 种情绪状态机（带迟滞） |
| `bond` | 关系度 0-100，每日衰减 |
| `owner_profile` | 她眼里的你：习惯/喜好/雷点 |
| `reflection` | 自我反思素材 |
| `trace` | 每轮 in/out 记录 |

## 自主
| 插件 | 说明 |
|---|---|
| `idle_think` | 驱动力（好奇/无聊）+ 兴趣库 + 话题跟进 + 写笔记 |
| `proactive` | 主动找人（带来源校验，禁止编造） |
| `topic_thread` | 没聊完的事，隔天接上 |
| `daily_report` | 每天固定时间发健康简报 |
| `context_log` / `zz_composer` | 上下文体积记录 + 超预算裁剪 |

## 感知
| 插件 | 说明 |
|---|---|
| `group_watchdog` | 看群、记录、按需提醒你 |
| `group_read` | 读群记录 |
| `people` | 群友画像 |
| `ambient` | 潜意识天气（知道但不说） |
| `image_note` | 看图记录 |
| `files` | 读文件（docx/pdf/xlsx/txt） |
| `file_out` | 生成文件并发回 |

## 工具
| 插件 | 说明 |
|---|---|
| `web_search` | 搜索（Firecrawl 免密钥 + 多引擎兜底） |
| `search_inject` | 判断是否联网，提前查好注入 |
| `bili` | B 站搜索（WBI 签名，免登录） |
| `community` | B 站评论区 + RSS |
| `daily_tools` | 天气（中国天气网） |
| `blackjack` | 21 点 |
| `sticker` | 表情包收集/发送（GIF 支持） |
