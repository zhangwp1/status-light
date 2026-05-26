# Status Light

桌面悬浮状态指示灯 — 纯 Python + tkinter 实现，通过本地 HTTP API 接收指令，可集成到 Claude Code hooks 中自动反映 AI 工作状态。

## 效果预览

一个 100x100 像素的圆形悬浮窗口，始终置顶显示，支持 8 种状态模式，每种模式有独立的颜色和动画效果：

| 模式 | 颜色 | 动画 | 说明 |
|------|------|------|------|
| `thinking` | 紫色 | 呼吸 | 思考中 |
| `ai` | 青色 | 呼吸 | AI 生成 |
| `busy` | 黄色 | 闪烁 | 执行中 |
| `success` | 绿色 | 无 | 成功 |
| `error` | 红色 | 快速闪烁 | 失败 |
| `alarm` | 红/黄交替 | 交替闪烁 | 警告 |
| `idle` | 灰蓝 | 无 | 空闲 |
| `off` | 深灰 | 无 | 关闭 |

## 环境要求

- Python >= 3.12
- tkinter（Python 标准库自带，大多数发行版已包含）
- 纯标准库实现，无需安装任何 pip 包

## 安装

```bash
git clone <repo-url>
cd status_light
uv run status-light
```

项目使用 [uv](https://docs.astral.sh/uv/) 管理运行环境，首次运行时会自动创建虚拟环境。

## 使用方式

### 启动窗口

```bash
uv run status-light
```

窗口启动后监听 `127.0.0.1:19980`，始终保持桌面置顶。同一时间只能运行一个实例。

### 发送状态指令

```bash
uv run status-light-send thinking
uv run status-light-send busy
uv run status-light-send success
```

### 窗口交互

- **左键拖拽**：移动窗口位置（关闭时自动记忆位置）
- **右键点击**：弹出菜单，可手动切换模式或退出程序

## API

| 方法 | 路径 | Content-Type | 说明 |
|------|------|-------------|------|
| POST | `/status` | `application/json` | 设置模式，body: `{"mode": "<mode>"}` |
| GET | `/status` | — | 获取当前模式，返回 `{"mode": "<mode>"}` |
| GET | `/health` | — | 健康检查，返回 `ok` |

## Claude Code 集成

在 `.claude/settings.json` 中配置 hooks，即可让状态灯自动同步 Claude Code 的工作状态：

```json
{
  "hooks": {
    "preToolUse": [
      {
        "command": "uv run status-light-send busy",
        "matcher": ""
      }
    ],
    "postToolUse": [
      {
        "command": "uv run status-light-send thinking",
        "matcher": ""
      }
    ],
    "stop": [
      {
        "command": "uv run status-light-send success",
        "matcher": "completed"
      },
      {
        "command": "uv run status-light-send error",
        "matcher": "error"
      }
    ]
  }
}
```

## 项目结构

```
src/status_light/
├── __init__.py      # 空文件，标记为 Python 包
├── app.py           # tkinter 主窗口 + HTTP 服务端
└── send.py          # CLI 客户端，发送模式切换指令
```

## 技术要点

- **线程安全**：HTTP handler 通过 `queue.Queue` 将模式指令推入队列，主线程在动画循环中取出执行，避免 tkinter 跨线程操作问题
- **颜色过渡**：RGB 三通道线性插值，过渡时长 300ms
- **动画帧率**：~30fps（每 33ms 刷新一次）
- **位置记忆**：窗口坐标持久化到 `~/.status_light/config.json`
- **单例锁**：通过 `~/.status_light/pid` 防止重复启动
