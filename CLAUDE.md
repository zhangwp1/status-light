# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

桌面状态灯 — 纯 Python + tkinter 实现的悬浮状态指示窗口，通过本地 HTTP API 接收指令，可集成到 Claude Code hooks 中自动反映 AI 工作状态。

## 启动方式

```bash
uv run status-light
```

窗口启动后监听 `127.0.0.1:19980`，始终保持桌面置顶。整个进程作为单例运行，通过 `~/.status_light/pid` 防止重复启动。

## 发送状态指令

```bash
uv run status-light-send <mode>
```

有效 mode：`thinking` `ai` `busy` `success` `error` `alarm` `idle` `off`

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/status` | 设置模式，body: `{"mode": "<mode>"}` |
| GET | `/status` | 获取当前模式，返回 `{"mode": "<mode>"}` |
| GET | `/health` | 健康检查，返回 `ok` |

## Claude Code hooks 集成

`.claude/settings.json` 已配置 hooks 自动同步 AI 工作状态：

- `preToolUse` → `busy`（工具调用前）
- `postToolUse` → `thinking`（工具调用后）
- `stop`（completed）→ `success`；`stop`（error）→ `error`

修改 hooks 时注意：`status-light-send` 通过 HTTP 与窗口通信，窗口未启动时发送指令会失败但不影响 Claude Code 正常运行。

## 架构

```
send.py (CLI) ──HTTP POST──→ app.py (tkinter GUI + HTTP server)
                              ├── 窗口: 圆形指示灯 + 状态文字
                              ├── 动画: 呼吸/闪烁/交替
                              └── 线程: HTTPServer 接收指令
```

- `app.py`：tkinter 主窗口 + `http.server.HTTPServer` daemon 线程
- `send.py`：CLI 客户端，通过 `urllib` 发送模式切换请求
- **线程安全**：HTTP handler 通过 `cmd_queue`（`queue.Queue`）将模式推入队列，主线程在 `animate()` 循环中通过 `_poll_queue()` 取出并执行，避免 tkinter 跨线程操作问题
- **颜色过渡**：`_current_base_color()` 对 RGB 三通道做线性插值，过渡时长 300ms（`TRANSITION_S`）
- **动画系统**（`animate()` 每 33ms 触发一次，~30fps）：
  - `thinking`：正弦呼吸，周期 1.6s，亮度范围 25%~100%
  - `ai`：正弦呼吸，周期 2.5s，亮度范围 30%~100%
  - `busy`：方波闪烁，周期 1.0s，亮度范围 10%~100%
  - `error`：快速方波闪烁，周期 0.45s，亮度范围 5%~100%
  - `alarm`：红/黄交替闪烁，带亮度渐变边缘，周期 0.52s
  - `idle` / `success` / `off`：静态无动画
- **窗口交互**：左键拖拽移动，右键弹出模式切换菜单（含退出选项）
- **位置记忆**：关闭时将窗口坐标保存到 `~/.status_light/config.json`，启动时恢复

## 依赖

仅使用 Python 标准库（tkinter、http.server、json、urllib），无需 pip 包。Python >= 3.12。
