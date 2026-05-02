---
name: aws-msp-case-study-writing
description: Write and refine AWS MSP certification case study content — structured sections (titles, descriptions, TCO analysis, outcomes & success metrics, lessons learned) with quantified results, character limits, and proper attribution boundaries.
tags:
  - aws
  - msp
  - certification
  - case-study
  - writing
  - tco
---

# AWS MSP Case Study Writing

Write, refine, and format AWS MSP (Managed Service Provider) certification case study content. Covers all standard case study sections with conventions for language, structure, quantified metrics, and attribution boundaries.

## When to Use

When the user needs:
- Case study titles for AWS MSP certification submissions
- Case study short descriptions (180 or 300 character limits)
- Problem Statement / Proposed Solution sections
- TCO Analysis (Describe TCO Analysis Performed) — especially annual projections from quarterly baselines
- Outcomes of Project & Success Metrics (combined section)
- Lessons Learned
- General case study content refinement and polish

## Case Study Section Conventions

### Short Description (180 or 300 chars)

One paragraph covering: Customer → Challenge → MSP Solution → Key Results. 
- **No EDP attribution in description**: EDP is a client-AWS direct arrangement, not an MSP deliverable. Keep EDP in TCO section only.
- Quantify key metrics: automation coverage %, MTTR improvement, availability %, cost savings.
- End with business outcome: "使客户专注核心业务创新."

### Problem Statement / Proposed Solution

Problem → three-to-four pain dimensions. Solution → corresponding MSP service dimensions. 
- Ensure every pain point in Problem has a matching service response in Solution.
- Use consistent dimension naming across both sections.

### TCO Analysis (Describe TCO Analysis Performed)

**Critical conventions:**
- **Voice**: Write from present-day perspective analyzing historical data. If Q1 is complete and Q2-Q4 is projection, use past/analytical voice ("Q1 实际 $83,661；Q2 落地四项优化后降至 $80,261"), NOT future/predictive voice ("预计将节省").
- **Granularity**: Present TCO at **quarterly** level, not monthly. Monthly equal-split is misleading — real AWS bills vary by month (RI fee spikes on 1st, days-per-month variance, workload fluctuation).
- **EDP attribution**: OK to mention EDP in TCO as background data ("2024年8月落地，本季节省 $X"), but do NOT frame it as an MSP optimization achievement.
- **Optimization vs. baseline**: Always show "不做 MSP 优化的基线" vs. "MSP 服务介入后", with dollar amount and percentage savings.
- **Annual projection methodology**: Take Q1 actual as baseline, apply known optimization savings per subsequent quarter (SP coverage milestones, VPC Endpoint savings, Right-sizing savings), sum four quarters. Do NOT simply ×4 the baseline.
- **Avoid**: "毛费用" (use "EDP 折扣前费用"), P0/P1/P2 priority labels, "糊涂账", "可预测" (use "账单从粗放走向精细化" or "账单透明化、费用可视化").
- **Language**: No P0/P1/P2 labels in final output. Use natural priority ordering.
- Post-analysis: report actual expense data from invoices only, not target plans.

### Outcomes of Project & Success Metrics

MUST be combined into one section. Two patterns:

**Pattern A — Per-dimension (Value → Metric):**
```
- **运维效率提升**：运维从手工转为自动化...。覆盖率提升 60%+，告警误报降低 80%。
- **业务连续性保障**：Multi-AZ 冗余消除单点故障...。MTTR降至分钟级，可用性 99.9%+。
```

**Pattern B — One paragraph flowing:**
```
运维从手工转为自动化——覆盖率提升 60%+，告警误报降低 80%...Multi-AZ 冗余消除单点故障——MTTR降至分钟级...
```

### Lessons Learned

3-4 items, each one insight sentence. Formula: "X 不等于 Y" or "X 不 Y 就等于 Z". Avoid tool-centric framing; emphasize methodology and business value.

## Key Pitfalls

| Pitfall | Correction |
|---------|-----------|
| EDP discount framed as MSP outcome in description | Move EDP to TCO section only; it's a client-AWS arrangement |
| Monthly equal-split for projected quarters | Use quarterly totals only; monthly split is inaccurate |
| Future-tense "预计将" voice in TCO | Use past/analytical voice for completed analysis of historical data |
| "毛费用" phrasing | Use "EDP 折扣前费用" |
| P0/P1/P2 labels in final output | Remove priority labels; use natural ordering |
| "糊涂账" / "可预测" | Replace with "粗放→精细化" or "透明化、可视化" |
| Overly tool-centric Lessons Learned | Frame as methodology and process insights |

## Document Extraction

MSP case study source materials are typically in `.docx` format. Extract content with:

```bash
python3 -c "
from docx import Document
doc = Document('/path/to/report.docx')
for p in doc.paragraphs:
    if p.text.strip():
        print(p.text)
"
```

Paths use Windows format mounted under `/mnt/d/` in WSL. Common source directory:
```
/mnt/d/BaiduSyncdisk/MSP/项目流程/工作结果目录/01.第一版/
```
