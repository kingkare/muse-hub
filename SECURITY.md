# 安全策略

## 报告漏洞

请不要在公开 Issue 中披露可被利用的细节。通过仓库的 GitHub Security Advisories（Private vulnerability reporting）提交，或在 Issue 中只写「发现一个安全问题，希望私下沟通」，维护者会跟进。

## 部署建议

- 首次部署必须修改 `JWT_SECRET` 与 `ADMIN_PASSWORD`，不要使用示例值。
- 公网部署请放在 HTTPS 反向代理之后，并将 `CORS_ORIGINS` 收紧为实际域名。
- 反向代理的访问日志不要记录完整 query string；WebSocket 与下载已改用短期票据，但旧的 `?token=` 兼容入口仍存在，生产环境建议在代理层拒绝。
- Cookie、Webhook 地址与 OpenAI `/v1` Key 使用由 `JWT_SECRET` 派生的 Fernet 密钥加密存储，更换 `JWT_SECRET` 会使既有密文失效。
- 阅后即焚凭证只在内存中一次性消费，不进入数据库、日志与导出文件。

## 范围

本项目是个人自托管工具，使用 Meta Muse 的账号与协议，请遵守相关服务条款，并自行承担账号风险。
