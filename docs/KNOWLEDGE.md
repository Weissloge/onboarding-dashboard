# 知识库（▣ 知识库）

> UI 路由 `#knowledge`。v1.7.58 起接 API + 向量/关键词检索。  
> 功能总览：[`FEATURES.md`](./FEATURES.md) · Agent 接入：[`AI_ASSISTANT.md`](./AI_ASSISTANT.md)

---

## 一、定位

长期文档索引，供**页面浏览**与**语义搜索**（后续 AI 助手 RAG 共用同一检索 API）。

| 模块 | 生命周期 | 用途 |
|------|----------|------|
| **资讯** | 默认 3 天 | 时效阅读 |
| **知识库** | 长期 | 沉淀、检索、决策参考 |
| **产出** | 迭代中 | 交付物 → 可沉淀（待接） |

---

## 二、卡片字段

| 字段 | 说明 | 可编辑 |
|------|------|--------|
| `title` | 标题（UI 链出原文） | 仅 `manual` |
| `description` | 简介 — AI 生成，**RAG 主文本** | ✅ 主观 |
| `tags` | 标签 JSON 数组 | ✅ 主观 |
| `url` | 原文链接 | 仅 `manual` |
| `source_type` | 见下表 | ❌ 客观 |
| `doc_type` | doc/sheet/wiki/link/note/video/image | 仅 `manual` |
| `origin_id` | 溯源 id | ❌ |
| `external_id` | 去重键，如 `feishu:drive:{token}` | ❌ |
| `todo_id` / `goal_id` | 关联 | ✅ 主观 |
| `link_confidence` | 关联置信度 | ✅ 主观 |
| `feishu_modified_at` | 飞书侧修改时间（增量） | ❌ |
| `feishu_export_token` | 反向同步到飞书的 docx id | ❌ |
| `embedding` | 向量 BLOB | 系统自动 |

### 来源类型 `source_type`

| 值 | 含义 | 客观字段 |
|----|------|----------|
| `intel` | 资讯沉淀 | 标题/链接只读 |
| `feishu_doc` | 飞书云文档/wiki 同步 | 标题/链接/类型只读 |
| `output` | 产出沉淀（待接） | 同上 |
| `shared` | 他人分享 | 同上 |
| `manual` | 手动添加 | 标题/链接/类型也可改 |

API 响应含 `editable_fields`、`can_export_to_feishu`、`is_sourced`。

---

## 三、入库路径

| 来源 | 方式 |
|------|------|
| 资讯 | **「沉淀到知识库」** → 选飞书云文档文件夹 → 本地索引 + 飞书 docx；**成功后从资讯列表删除** |
| 飞书 | **自动** webhook + cron；或 **「同步飞书文档」** |
| 手动 | **「添加文档」** → `POST /api/knowledge` |
| 产出 | 待接 → `POST /api/output/{id}/promote-knowledge` |

入库流水线：`knowledge_summarize`（Hermes skill `onboarding-kb-summarize` / 规则）→ `embedding_client` 写向量。

---

## 四、飞书云文档同步（v1.7.63+）

### 权限

与日历/IM **同一飞书应用 + 用户 OAuth**，额外 scope：

- 读：`drive:drive:readonly`、`docx:document:readonly`、`docs:doc:readonly`、`wiki:wiki:readonly`、`wiki:space:retrieve`
- 写（反向同步）：`drive:drive`、`docx:document`

重新授权：`./scripts/feishu_reauth_im.sh` 或 `python3 scripts/feishu_oauth_setup.py`

### 正向（飞书 → 知识库）

| 来源 | 机制 |
|------|------|
| **我的云空间** | 从根目录 BFS 遍历文件夹（含快捷方式指向的文档） |
| **与我共享 / 协作文档** | 多关键词搜索 API（`search:docs:read`），补全不在个人目录里的有权限文档 |
| **知识库 Wiki** | 遍历有权限的知识空间及节点 |
| **Webhook** | `drive.file.edit_v1` 等 → 单条 debounce 索引 |

脚本：`scripts/feishu_doc_sync.py`（`--reconcile` 全量）

### 反向（知识库 → 飞书）

编辑弹窗 **「同步到飞书云文档」** → 选文件夹 → 创建 docx（标题+摘要+标签+原链）。

**不可反向同步：** 已是 `feishu_doc`、已有 `feishu_export_token`、或 `external_id` 以 `feishu:` 开头。

---

## 五、检索

```
GET /api/knowledge/search?q=Fable&limit=20
```

| 条件 | 模式 |
|------|------|
| `EMBEDDING_MODE=local` | **混合检索**（向量 + 关键词；英文实体词加权） |
| 未装 embedding | **关键词** fallback |
| `q` 为空 | 按 `created_at` 列表 |

页面搜索与后续 Agent **共用此接口**。

---

## 六、UI 操作

| 操作 | 说明 |
|------|------|
| 搜索框 | 语义/关键词 |
| 来源筛选 | intel / feishu_doc / manual … |
| 添加文档 | 手动入库 |
| 同步飞书文档 | 后台增量 |
| 全量同步 | 完整扫描 |
| **双击卡片** | 编辑描述/标签/关联；飞书来源客观字段只读 |

---

## 七、环境变量

```bash
EMBEDDING_MODE=local
LOCAL_EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
HF_ENDPOINT=https://hf-mirror.com          # 国内镜像
EMBEDDING_WARMUP=1                         # 启动后后台预热（默认开）
FEISHU_FOLDER_CACHE_TTL=300                # 沉淀弹窗文件夹列表缓存秒数

# 可选 API 回退
# EMBEDDING_MODE=api
# EMBEDDING_API_URL=…
# EMBEDDING_API_KEY=…
```

安装：`pip install -r requirements-kb.txt`（见 `scripts/install_kb_embedding.sh`）

### 性能（v1.7.131+）

| 优化 | 说明 |
|------|------|
| **embedding 预热** | `server` 启动时后台加载 `BAAI/bge-small-zh-v1.5`（`EMBEDDING_WARMUP=1` 默认开）；首条 `embed_text` 若预热未完成会等待，避免重复冷启动 |
| **跳过重复向量** | `_compute_and_store_embedding` 在 `embed_text` 未变且已有 BLOB 时不再重算 |
| **文件夹缓存** | `GET /api/feishu/docs/folders` 按 `parent_token` 内存缓存 `FEISHU_FOLDER_CACHE_TTL` 秒（默认 300） |

沉淀仍为 **同步** `POST /api/intel/{id}/promote-knowledge`：任一步（写库 / 向量 / 飞书 docx）失败即 4xx/5xx，前端 toast 报错。

---

## 八、API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/knowledge` | 列表 |
| GET | `/api/knowledge/search?q=` | 搜索 |
| GET | `/api/knowledge/stats` | 统计（含 embedding 模式） |
| POST | `/api/knowledge` | 新建 |
| PATCH | `/api/knowledge/{id}` | 更新（按 source 校验字段） |
| DELETE | `/api/knowledge/{id}` | 删除 |
| POST | `/api/knowledge/{id}/reindex` | 重生成描述+向量 |
| POST | `/api/intel/{id}/promote-knowledge` | 资讯沉淀 |
| POST | `/api/sync/feishu-docs` | 飞书拉取（`?reconcile=true` 全量） |
| GET | `/api/feishu/docs/folders` | 文件夹列表（反向同步） |
| POST | `/api/knowledge/{id}/export-feishu` | 反向同步到飞书 |

---

## 九、后端模块

| 文件 | 作用 |
|------|------|
| `knowledge_client.py` | 表结构、CRUD、混合搜索、promote |
| `knowledge_summarize.py` | 描述+标签生成 |
| `embedding_client.py` | 本机/API 向量 |
| `feishu_doc_client.py` | 飞书拉取/导出/webhook 单条 |
| `feishu_events.py` | `drive.file.*` 事件处理 |

---

## 十、待做

- [ ] 产出 → 知识库（见 [`OUTPUT.md`](./OUTPUT.md)）
- [ ] Hermes Skill `kb-search` → AI 助手（见 [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)）
- [ ] 表格/多维表格正文抽取（当前仅标题+链接）
