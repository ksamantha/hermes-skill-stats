---
name: aws-msp-checkpoint-prep
description: AWS MSP (Managed Service Provider) certification audit preparation — map Technical Validation checkpoints to evidence, identify gaps, and prepare audit responses.
tags:
  - aws
  - msp
  - certification
  - audit
  - compliance
---

# AWS MSP Checkpoint Preparation

Analyze individual AWS MSP Technical Validation checkpoints for audit readiness. For each checkpoint: extract the requirement from the checklist, find evidence in the document repository, and produce structured audit response guidance.

## When to Use

When preparing for AWS MSP VCL 7.1 certification audit and need to:
- **Set up evidence folder structure** — Create the physical directory hierarchy matching the VCL 7.1 checklist's 60 control items, with proper Chinese labeling and README templates per checkpoint
- **Self-assessment form guidance** — Understand the form structure, columns, writing conventions, and common pitfalls when filling out the MSP Validation Checklist spreadsheet
- **Analyze a specific checkpoint** (e.g., OPS-014 Knowledge Management) — Extract the full requirement, map evidence, identify gaps
- Extract the full requirement from the Calibration Guide (not just the Checklist one-liner)
- Map existing documents to checkpoint evidence requirements
- Identify gaps in current evidence
- Prepare how to answer the auditor live

## Workflow

### Step 1 — Read the Full Checkpoint from Calibration Guide

The Checklist (`MSP认证Checklist-VCL71.md`) only has a one-line summary per checkpoint. The **Calibration Guide** (Part 2 for Operations) has the full detail: Why it matters, Criteria for Passing, How to Implement, and good response examples. Use it.

Obsidian paths (may be stale — check first):
```
${OBSIDIAN_VAULT}/AWS/合作伙伴认证/MSP/AWS MSP VCL 7.1 Calibration Guide - Technical Validation Part 2.md
${OBSIDIAN_VAULT}/AWS/合作伙伴认证/MSP/VCL 7.1 Calibration Guide - Technical Validation Part 1.md
${OBSIDIAN_VAULT}/AWS/合作伙伴认证/MSP/AWS MSP VCL 7.1 Calibration Guide - Prerequisites.md
```

If not found in Obsidian, check the MSP project root directly:
```
/mnt/d/BaiduSyncdisk/MSP/MSP-checklist-Guide.md
```
This file contains the full Calibration Guide (all sections). Use `grep` to locate specific checkpoints:
```bash
grep -n "OPS-012\|Anomaly Detection" "/mnt/d/BaiduSyncdisk/MSP/MSP-checklist-Guide.md"
```

Extract OPS-XXX from Part 2 (Section 6: Operations, covers OPS-001~OPS-018):
```bash
grep -A 30 "OPS-XXX\|Knowledge Management" \
  "${OBSIDIAN_VAULT}/AWS/合作伙伴认证/MSP/AWS MSP VCL 7.1 Calibration Guide - Technical Validation Part 2.md"
```

Also extract the Checklist summary:
```bash
grep -A 6 "^### OPS-XXX" "${OBSIDIAN_VAULT}/AWS/msp认证项目/认证标准/MSP认证Checklist-VCL71.md"
```

### Step 2 — Search for Evidence Materials

The document repository is at:
```
D:/BaiduSyncdisk/MSP/项目流程/工作结果目录/01.第一版/
```

> **Important:** `grep` on `.docx` files returns nothing — docx is a zip of XML binaries. Use `python-docx` (cleaner output):

```bash
python3 -c "
from docx import Document
doc = Document('/path/to/document.docx')
for p in doc.paragraphs:
    if p.text.strip():
        print(p.text)
" 2>/dev/null
```

Or search across all docx files at once:
```bash
find "D:/BaiduSyncdisk/MSP/项目流程/工作结果目录/01.第一版/" -type f -name "*.docx" \
  -exec python3 -c "
import sys
from docx import Document
doc = Document(sys.argv[1])
for p in doc.paragraphs:
    if 'keyword' in p.text:
        print('FILE:', sys.argv[1])
        print(p.text)
" {} \; 2>/dev/null
```

### Step 3 — Read the Key Documents

Use the zipfile method above to extract text from matched `.docx` files. Key documents per topic:

| Topic | Primary Document | What to Look For |
|-------|-----------------|------------------|
| Knowledge Management | `Stonelink-AWS云上管理规范-V1.5.docx` | Chapter 8 (一) 知识管理, 知识库建设, Runbook, 生命周期 |
| SLA/Service Level | `Hashkey_AWS MSP服务SOW.docx` | Chapter 8 SLA, MBR |
| Monitoring/SOPs | `AWS 监控告警标准操作程序 (SOP).docx` | Runbook index (7.3), event flow, auto-remediation |
| Change Management | `AWS_MSP_变更测试报告-*.docx` | CHG-23 Terraform apply/destroy |
| Cost/FinOps | `AWS_MSP_月度服务报告-*.docx` | Cost optimization, reserved instance coverage |
| Migration | `AWS_MSP_方案设计_*.docx` | 7Rs, portfolio discovery |

### Step 4 — Produce the Analysis

For each checkpoint, produce a structured response in Chinese with these sections:

1. **指南原文（中文翻译）** — Translate the full Calibration Guide entry (Why, Criteria, How to Implement)
2. **推理分析** — Break down what the checkpoint actually requires; identify the three key dimensions (有没有/全不全/活不活 for knowledge-type; similar logic for others)
3. **最终交付物** — Specific evidence format (demo vs. document vs. log); table of deliverables
4. **怎样应答** — Opening talking points + demo walkthrough path (step-by-step what to show the auditor)
5. **现有材料对应** — Map each requirement sub-item to specific documents and pages/sections
6. **差距识别与建议** — Gap analysis; label each gap risk level (高/中/低); most urgent action item

> **Note:** For OPS-014 (Knowledge Management) and OPS-011 (Runbooks), evidence must be a **live demo** of the actual system — not just documents. Prepare screenshots or screen-share of the Wiki/Confluence knowledge base.

## Checkpoint Coverage Reference

| Section | Checkpoints | Count |
|---------|------------|-------|
| B1. Business | BUS-001 ~ BUS-004 | 4 |
| B2. People | PEO-001 ~ PEO-003 | 3 |
| B3. Governance | GOV-001 ~ GOV-006 | 6 |
| B4. Platform | PLAT-001 ~ PLAT-005 | 5 |
| B5. Security | SEC-001 ~ SEC-010 | 10 |
| B6. Operations | OPS-001 ~ OPS-018 | 18 |

## Evidence Directory Structure

Key folders in the repository:
- `001.公司战略管理/` — CCoE, governance, operations improvement
- `002.公司制度管理/` — Company policies, HR, security
- `003.运营销售管理/` — Sales and operations management
- `004.产品技术管理/001.AWS云管理/05.AWS MSP 项目/02.项目资料/` — Customer case materials organized by case (Case1-Hashkey, Case2-BluePulse, etc.)

Each case typically contains:
- `01.前期/` — Sales proposals, SLA/contract documents
- `02.规划设计/` — SOW, design documents, MSP service checklists
- `03.构建/` — Implementation documents, monitoring SOPs, tool deployment
- `04.运行优化/` — Monthly reports, change test reports, RCA documents

## Critical Distinctions to Watch For

**OPS-012 Anomaly Detection vs Cost Anomaly Detection:**
- `CloudWatch Anomaly Detection` = ML-based anomaly detection on operational metrics (CPU, memory, latency, etc.) — this is what OPS-012 requires
- `Cost Anomaly Detection` = ML-based anomaly detection on AWS billing/cost data — this is a FinOps/Cost Management tool, NOT OPS-012 evidence
- Evidence documents often mention "成本异常检测" (Cost Anomaly Detection) but this does NOT satisfy OPS-012 requirements
- When auditing OPS-012, you must show CloudWatch Anomaly Detection or Amazon DevOps Guru, not Cost Anomaly Detection

## Common Evidence Patterns by Checkpoint Type

| Checkpoint Type | Common Evidence Sources |
|-----------------|------------------------|
| SLA/Service Level | SLA documents, monthly service reports, SOW sections |
| ITSM/Platform | Monitoring SOPs, ITSM platform descriptions, change test reports |
| Security | AWS Config, CloudTrail, security deployment docs |
| Deployment/Rollback | CI/CD pipeline docs, change test reports, deployment SOPs |
| Runbooks | Monitoring SOP (section 7), RCA reports (引用Runbook) |
| Cost/FinOps | Monthly cost reports, TCO analyses |
| Migration | Migration assessment docs, project SOWs |

## Key Documents Reference

Highest-signal documents per checkpoint class:

| Document | Checkpoints Covered |
|----------|-------------------|
| `Hashkey_AWS MSP服务SOW.docx` | OPS-001 (SLA), OPS-005 (ITSM), OPS-007 (Change) |
| `AWS 监控告警标准操作程序 (SOP).docx` | OPS-010 (Monitoring), OPS-011 (Runbooks), OPS-014 (Knowledge — SOP is knowledge content) |
| `Stonelink AWS 部署实施管理规范.docx` | OPS-009 (CI/CD), OPS-006 (Release) |
| `AWS_MSP_变更测试报告-*.docx` | OPS-005, OPS-007, OPS-009 (cross-checkpoint evidence) |
| `AWS_MSP_月度服务报告-*.docx` | OPS-001 (MBR), OPS-010 (metrics) |
| `Stonelink-AWS云上管理规范-V1.5.docx` | OPS-014 (知识管理体系), OPS-001/004/005 (ITIL框架), OPS-010 (监控) |
| `Stonelink 云卓越中心（CCoE）章程.docx` | OPS-001 (CCoE governance) |
| `RCA_Hashkey_*.docx` | OPS-011 (Runbook references), OPS-012 (Anomaly) |
| `AWS服务协议_MSP补充协议_7x24_Hashkey.docx` | OPS-001 (P1/P2/P3 SLA tiers) |

## Per-Checkpoint Evidence Patterns

| Checkpoint | Evidence Type | Demo vs. Doc |
|------------|--------------|--------------|
| OPS-001 Service Level | SLA doc + MBR process | Doc |
| OPS-005 ITSM Platform | ITSM demo (5 capabilities) | **Demo** |
| OPS-007 Config Management | AWS Config + change records | Doc + tool demo |
| OPS-009 Deployment Pipelines | CI/CD pipeline + history | Doc + sandbox demo |
| OPS-011 Runbooks | Actual runbooks used | **Demo** |
| OPS-012 Anomaly Detection | CloudWatch/DevOps Guru | Tool demo |
| OPS-014 Knowledge Management | Knowledge base | **Demo** (live system) |
| OPS-015 Disaster Recovery | Backup jobs + recovery test | Doc + test |

## Evidence Folder Structure Setup

When the user asks to set up or verify the evidence directory hierarchy, create the full 12-category, 60-checkpoint folder tree under the target path (typically `D:/BaiduSyncdisk/MSP/项目流程/工作结果目录/认证材料/`).

### Complete Directory Tree

Use `mkdir -p` to create all folders in one pass. The full structure:

```text
认证材料\
├── 01-先决条件\
│   ├── 01-业务\BUSP-001-网络存在
│   │               BUSP-002-销售和营销认证
│   │               BUSP-003-客户案例研究
│   ├── 02-人员\PEOP-001-人员技能
│   ├── 03-治理\GOVP-001-供应商管理
│   │               GOVP-002-运营改进
│   │               GOVP-003-可持续发展承诺
│   ├── 04-平台\PLATP-001-专家设计审查
│   ├── 05-安全\SECP-001-访问密钥暴露检测
│   │               SECP-002-公共资源
│   └── 06-运营\OPSP-001-事件管理
│                   OPSP-002-问题管理
│                   OPSP-003-部署风险管理
│                   OPSP-004-云财务管理
│                   OPSP-005-服务连续性
│
└── 02-技术验证\
    ├── 01-业务\BUS-001-公司概况
    │               BUS-002-MSP实践增长
    │               BUS-003-财务规划与报告
    │               BUS-004-市场推广GTM
    ├── 02-人员\PEO-001-人员入职
    │               PEO-002-云卓越中心CCOE
    │               PEO-003-人员离职
    ├── 03-治理\GOV-001-风险与缓解计划
    │               GOV-002-客户满意度
    │               GOV-003-数据所有权与客户离场
    │               GOV-004-运营就绪性
    │               GOV-005-共享责任模型
    │               GOV-006-可持续性最佳实践
    ├── 04-平台\PLAT-001-客户环境隔离
    │               PLAT-002-解决方案能力
    │               PLAT-003-非功能性需求
    │               PLAT-004-Well-Architected
    │               PLAT-005-AWS服务专业知识
    ├── 05-安全\SEC-001-安全政策和程序
    │               SEC-002-安全意识培训
    │               SEC-003-AWS账户配置
    │               SEC-004-身份和访问管理
    │               SEC-005-策略管理
    │               SEC-006-基于角色的访问
    │               SEC-007-多因素认证
    │               SEC-008-漏洞管理
    │               SEC-009-安全事件日志记录
    │               SEC-010-SaaS工具账户访问
    └── 06-运营\OPS-001-服务级别管理
                    OPS-002-AWS支持计划-合作伙伴
                    OPS-003-AWS支持计划-客户
                    OPS-004-服务台运营
                    OPS-005-ITSM平台
                    OPS-006-发布管理
                    OPS-007-配置管理
                    OPS-008-补丁管理
                    OPS-009-客户部署管道
                    OPS-010-事件管理与动态监控
                    OPS-011-运营Runbook
                    OPS-012-异常检测
                    OPS-013-预测监控与AIOps(推荐)
                    OPS-014-知识管理
                    OPS-015-灾难恢复
                    OPS-016-云财务管理
                    OPS-017-迁移
                    OPS-018-人工智能(推荐)
```

Total: 12 section folders + 60 checkpoint subfolders = **77 directories**.
Mandatory controls: 58 | Recommended: 2 (OPS-013, OPS-018)

### README.txt Template Per Checkpoint

After creating folders, generate a README.txt in each checkpoint folder with this structure:

```
{编号} - {中文名} ({英文名})

{必填项|推荐项} | 负责人：{姓名}

要求：{核心要求摘要}

存放说明：{应放置何种证据材料的描述}
```

The content should pull from the Calibration Guide's "Criteria for Passing" section. Include specific evidence format requirements, document types expected, and key pitfalls to avoid.

### Procedure

1. Create all directories with `mkdir -p`
2. Generate README.txt for each checkpoint — iterate in code (watch execute_code 50-call limit; split into batches if needed)
3. Verify total counts: `find . -type d | wc -l` = 77, `find . -name "README.txt" | wc -l` = 60

When the user asks how to fill out the AWS MSP self-assessment form (自评表), use **only Obsidian vault sources** for reference material. Do not reference `/mnt/d/BaiduSyncdisk/MSP/` project files for form-level guidance.

### Form Overview

The self-assessment is an **Excel spreadsheet** — the MSP Validation Checklist VCL 7.1. It's the first deliverable submitted to AWS. Two parts:
- **Part A: MSP Prerequisites** (15 controls) — BUSP-001~003, PEOP-001, GOVP-001~003, PLATP-001, SECP-001~002, OPSP-001~005
- **Part B: Technical Validation** (46 controls) — BUS-001~004, PEO-001~003, GOV-001~006, PLAT-001~005, SEC-001~010, OPS-001~018
- Total: 61 controls (59 Mandatory + 2 Recommended)

### Six Columns to Fill

| Column | Content | Notes |
|--------|---------|-------|
| **ID** | Control ID (e.g., BUSP-001) | Pre-filled |
| **Requirement Description** | AWS original requirement (English) | Pre-filled |
| **Met?** | Yes / No | All Mandatory must be Yes at submission time |
| **Partner Response** | Your compliance narrative | **Most critical column** |
| **文档所在位置** | Evidence folder path | e.g., `01.公司资料与管理规章制度\05.CCOE框架\` |
| **对应文档及章节** | Specific file + chapter | e.g., `CCOE框架.docx，2.3 治理结构` |

### Partner Response Writing Rules (from Calibration Guide Good/Bad Examples)

**✅ DO:**
- Be specific: name exact tools, processes, roles (not "we have a process" — say "iTop ITSM + EventBridge → SNS → iTop REST API auto-creates tickets")
- Cover ALL sub-requirements one by one (e.g., OPS-005 requires 5 capabilities — address each)
- Explain HOW you do it, not just THAT you do it
- Reference specific document chapters by name and section number
- Include quantified metrics when available ("MTTR reduced 50%", "availability ≥ 99.99%")

**❌ NEVER (these are Unacceptable in the Calibration Guide):**
- "We have experienced staff who know what to do" (no documented process)
- "We manually check periodically" (automation required for many controls)
- "The customer handles their own security" (MSP must own it)
- "We don't have formal documentation but we always do it" (must be formalized)
- "We have multiple AWS Competencies so we don't need this" (controls are independently verified)

### Key Distinctions

- **Prerequisites (15 controls)** — Calibration Guide provides **Good Example** and **Unacceptable Example** responses. Study these as model answers.
- **Tech Validation (46 controls)** — Only **Criteria for Passing** provided. Use those as your checklist — every criteria must be addressed in Partner Response.
- **Demo vs Doc** — Some controls require live system demonstration at audit (OPS-005, OPS-010, OPS-011, OPS-014), not just document submission. Partner Response should describe what the auditor will SEE.
- **Time-bound evidence** — Many controls require evidence from the past 18 months. Don't submit stale materials.
- **No reuse** — Case studies cannot be reused from previous MSP audits (BUSP-003).
- **Two independent customers** — PLAT-002/003/004, OPS-017, and others require 2 separate customers. Same customer can't serve double duty.
- **Exemptions available** — SEC section (all 10): MSSP Competency exempts. OPS-009: DevOps Competency exempts. PLAT-005: 3+ Competencies exempts. OPS-017: Migration Competency exempts.

### Obsidian Vault Reference Files

Key files in the Obsidian vault for self-assessment guidance and progress tracking:

| File | Content |
|------|---------|
| `AWS/合作伙伴认证/MSP/AWS MSP VCL 7.1 Calibration Guide - Prerequisites.md` | Full Calibration Guide for 15 Prerequisites controls (with Good/Bad examples) |
| `AWS/合作伙伴认证/MSP/VCL 7.1 Calibration Guide - Technical Validation Part 1.md` | Tech Validation Sections 1-5 (BUS/PEO/GOV/PLAT/SEC) |
| `AWS/合作伙伴认证/MSP/AWS MSP VCL 7.1 Calibration Guide - Technical Validation Part 2.md` | Tech Validation Section 6 (Operations: OPS-001~018) |
| `AWS/msp认证项目/认证标准/MSP认证最佳实践指南-VCL71.md` | Condensed Chinese summary of all 46 Tech Validation controls |
| `AWS/msp认证项目/项目管理/VCL71-全量控制项覆盖状态评估.md` | Current per-control coverage status (🟢/🟡/🔴) with gaps and action items |
| `AWS/msp认证项目/项目管理/MSP认证咨询项目进度跟踪.md` | Project-level progress tracking with priorities and deadlines |

### Current Progress (as of last assessment)

- 🟢 Covered: 6/59 Mandatory (GOVP-001, GOVP-003, OPSP-002, OPSP-004, GOV-005, OPS-017)
- 🟡 Partial: 11/59 (BUSP-002, PEOP-001, GOVP-002, PLATP-001, SECP-001~002, BUS-002, GOV-004, PLAT-002/003/004/005, SEC-001, OPS-001/011/015)
- 🔴 No evidence: 42/59 — largest gap in SEC (10 items) and OPS (most items)

Check `VCL71-全量控制项覆盖状态评估.md` for the latest status before answering progress questions.
