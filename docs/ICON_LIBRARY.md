# 图标库（崩铁贴纸）

看板 UI 使用米游社 Wiki [游戏表情包合集](https://bbs.mihoyo.com/sr/wiki/content/2391/detail) 中的官方 Q 版贴纸，本地打包为静态资源，仅供个人内部看板使用。

## 目录结构

```
static/
├── icon-library.js          # 前端 lookup API（IconLibrary）
└── icon-library/
    ├── manifest.json        # 完整目录：id、label、tags、来源说明
    └── icons/               # PNG 资源（128×128，透明底）
```

FastAPI 挂载 `/static`（见 `server.py`），生产环境随项目 rsync 一并部署。

## 前端用法

页面加载 `/static/icon-library.js` 后，在 React 组件内使用：

```jsx
<Sticker id="section.goals" size={30} className="menu-sticker" />
```

尺寸由 `ICON_SZ` 常量统一管理（菜单 32、顶栏 30、层级 28、Chip 18 等）。

`Sticker` 定义在 `index.html` 内，内部调用 `IconLibrary.url(id)` 解析路径。

### 常用 ID

| ID | 用途 |
|----|------|
| `section.logo` | 侧边栏 Logo、登录页 |
| `section.goals` | 目标模块 |
| `section.todos` | 待办模块 |
| `section.communication` | 沟通模块 |
| `section.intel` | 资讯模块 |
| `section.knowledge` | 知识库模块 |
| `section.ai` | AI工作助手、移动端入口 |
| `goal.quarterly` / `goal.monthly` / `goal.short_term` | 目标层级标题 |
| `status.*` | 待办/目标状态 Chip |
| `priority.*` | 优先级 Chip |
| `domain.*` | 工作/生活/学习 Chip |
| `intel.tier.*` | 资讯三层标题 |
| `kb.*` | 知识库分类与筛选 |
| `comm.tab.*` / `comm.purpose.*` | 沟通 Tab 与目的 Chip |
| `status.done` / `status.blocked` | 状态贴纸 |

完整列表见 `static/icon-library/manifest.json`。

## JavaScript API

```javascript
IconLibrary.url('section.todos')     // → /static/icon-library/icons/todos-clipboard.png
IconLibrary.label('section.todos')   // → 待办
IconLibrary.tags('section.todos')    // → ['nav', 'section', 'menu']
IconLibrary.byTag('menu')            // 按 tag 筛选 id 列表
IconLibrary.ids()                    // 全部 id
```

## 更换或新增图标

1. 在 Wiki 页面点击贴纸放大后保存 PNG。
2. 放入 `static/icon-library/icons/`，建议文件名用语义英文（如 `comm-heart.png`）。
3. 在 `manifest.json` 增加条目（`file`、`label`、`tags`、可选 `source`）。
4. 在 `icon-library.js` 的 `ICONS` 对象中同步增加同 id 条目（两处需保持一致）。
5. 在 UI 中将对应位置的 `Sticker id` 改为新 id，或复用现有 id 只换 `file`。

可用 Python 批量缩图：

```bash
python3 - <<'PY'
from PIL import Image
im = Image.open('static/icon-library/icons/your-new.png').convert('RGBA')
im.thumbnail((128, 128), Image.Resampling.LANCZOS)
im.save('static/icon-library/icons/your-new.png', optimize=True)
PY
```

## 混搭对照（v1.7.75）

| 模块 | 文件 | 角色/系列 |
|------|------|-----------|
| Logo | `logo-numby.png` | Numby · 呜呜伯 |
| 目标 | `goals-confident.png` | 银狼 · 4.2 |
| 待办 | `todos-clipboard.png` | 三月七 · 4.2 |
| 沟通 | `comm-heart.png` | 浣熊 · 4.2 |
| 资讯 | `intel-hack.png` | 银狼 · 4.2 |
| 知识库 | `kb-books.png` | 三月七 · 4.2 |
| AI | `ai-pom.png` | 帕姆 · 4.2 |

`icons/` 下另有 `misc-*` 备用贴纸，可在 manifest 中按 id 启用。
