# Hermes Skill Stats (hss)

> 📊 统计和追踪 Hermes Agent Skills 的创建、更新、删除历史

## 快速开始

```bash
# 建立初始基线
hss snapshot --init

# 后续每次操作 Skill 后记录变更
hss snapshot

# 查看全局统计
hss stats

# 查看 Top 10 最活跃的 Skill
hss stats --top 10

# 查看某个 Skill 的详细信息
hss info aws-msp-case-study-writing

# 列出所有用户自建的 Skill
hss list --source user

# 设置定时自动快照（每30分钟）
crontab -e
# */30 * * * * cd /home/hw/workspace/hermes-skill-stats && hss snapshot
```

## 原理

`hss` 将 `~/.hermes/skills/` 的内容镜像到本仓库的 `data/skills/` 目录，利用 Git 追踪每一次变更。通过解析 `git log` 来计算每个 Skill 的创建、更新、删除次数。

```
~/.hermes/skills/  ──镜像──▶  data/skills/  ──Git追踪──▶  统计结果
```

## 项目结构

```
hermes-skill-stats/
├── src/           # 源代码
├── data/skills/   # skills 镜像（由 hss snapshot 自动维护）
├── tests/         # 测试
└── docs/          # 设计文档
    ├── FEASIBILITY.md
    ├── REQUIREMENTS.md
    └── DESIGN.md
```

## 文档

- [可行性分析](FEASIBILITY.md)
- [需求说明](REQUIREMENTS.md)
- [架构设计](DESIGN.md)

## License

MIT
