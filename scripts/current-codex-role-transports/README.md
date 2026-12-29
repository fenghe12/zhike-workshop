# 当前代理请求传输

这两份脚本来自学校实际执行源码。它们保存请求，等待当前真实代理写入回答，再返回该回答。脚本本身不进行模型推理，也不会自动生成审阅结果。

作者身份保留为 `/root/formal_deeppresenter_execution`。独立审阅保留 `/root` 与 `/root/codex_ppt_slide_01` 的实际分派。数学作者为 01 的素材仍交 Root 独立查看。新会话不能通过改写身份字段复用旧审阅身份。

本机适配仅改变持久目录配置，并将服务启动移入 `main()`。模块导入不会创建队列或启动服务器。独立审阅启动入口不修改旧队列状态。原始学校脚本另存于整合目录的 `before-local-role-transport-adaptation`。

实际启动前必须显式设置 `SMARTCOURSE_ROOT` 与 `SMARTCOURSE_PERSISTENT_ROOT`，两者须为持久化目录，前者须位于后者内。`PYTHONPATH` 指向本项目 `backend/smartcourse`。作者端口为 17816，独立审阅端口为 17817。当前源码整合没有启动这些服务。

自动检查通过仅表示单元测试和源码整合完成。课程人工签收、最终媒体检查及原口形未通过状态保持各自记录。
