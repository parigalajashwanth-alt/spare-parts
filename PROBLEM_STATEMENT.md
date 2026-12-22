# Predictive Spare Parts Inventory and Procurement Assistant

**ID:** MF03 / Manufacturing & Industry 4.0  
**Complexity:** COMPLEX  
**Tags:** `ML/DL` `RAG` `MULTI-AGENT`  
**Scope:** 16+ working hours / 8 students per team (Generative AI Hackathon — Student problem statements)

---

## 2. Scenario Description

A manufacturing company operates several production lines and stores spare parts such as bearings, motors, belts, sensors, filters and valves. Each part has a code, description, machine compatibility, supplier, price and delivery lead time. Some parts are used regularly; others are needed only after a breakdown. Stock can fall due to usage, unexpected failures or late deliveries. Some stock may already be reserved for another job, and similar-looking substitutes may not be compatible.

The purchase team needs to predict demand and order before stock runs out, while avoiding excess stock that blocks money, storage space or becomes obsolete. For urgent breakdowns, the company may need immediate delivery instead of the normal supplier lead time.

## 3. Problem Description

Develop an intelligent Spare Parts Demand Forecasting and Procurement Application using past usage, current stock, open maintenance jobs, machine condition records and supplier delivery history. Predict each part's future demand and identify possible stock-outs. Show usable and reserved quantities, expected usage, open purchase orders, lead time, forecast demand, estimated stock-out date and suggested reorder quantity. Let the user review or change the quantity and prepare a draft purchase order for approval; do not place real orders.

Support planned replenishment and urgent procurement. For an urgent request, the user enters the machine, part, quantity and required delivery time. Search available stock, compatible alternatives and suppliers; compare delivery time, cost and risk. Show shortages clearly and route unsafe or uncertain choices for human action.

Classify over-inventory risk for each part as **HIGH**, **MEDIUM** or **LOW** using stock, forecast demand, usage frequency, shelf life (if relevant), criticality, machine compatibility, lead time and open orders. Explain the risk and suggest controls: pause/reduce future orders, use existing stock first, review open orders or check use on other compatible machines. Search parts by code, description, common name, abbreviation, machine model or supplier code. Use machine and part details to find likely matches, but require confirmation before accepting a substitute.

## Critical Thinking Twist

A plant has 12 bearings `BRG-204`; four are reserved. Forecast demand for 30 days is 15. The regular supplier needs 12 days and has only five units on open order. A breakdown now needs three more within 24 hours. Another supplier offers similar part `BRG204-A` for delivery tomorrow, but compatibility is unconfirmed. Calculate usable stock and shortage, search the correct part, compare urgent options and identify approvals needed. **Do not assume the similar part is compatible.**

## Data, Evaluation and Acceptance Targets

- Create **50–100 fictional records**: 20–30 spare parts, 5–8 machines, 2–4 suppliers and 6–12 months of weekly or monthly usage. Include steady and sudden demand, breakdowns, delayed deliveries, reserved stock, open orders and excess stock.
- Provide **four short reference documents**:
  1. Part compatibility/substitutes
  2. Inventory and reorder policy
  3. Urgent procurement and approval limits
  4. Supplier delivery and purchase rules
- Include **old and revised versions** of at least one document with effective dates and retrieve the version applicable to each case.

## Core Features to Build

- Dashboard of parts nearing stock-out, forecast demand, suggested reorder quantity, estimated stock-out date and supplier lead time.
- Show HIGH/MEDIUM/LOW excess-stock risks with reasons.
- Let users inspect evidence, edit quantities and prepare draft orders.
- For urgent requests, show available/reserved stock, compatible alternatives, supplier availability, delivery time and extra cost.
- Separate confirmed facts from AI suggestions and highlight urgent versus routine actions.

## Advanced GenAI and Workflow Requirements

- Working web application to import sample data and search, review and act on a part.
- **ML** for forecasting and risk scoring.
- **Generative AI** to understand maintenance requests and supplier messages.
- **RAG** to retrieve/cite part compatibility, approved substitutes, procurement policy and supplier terms.
- At least **two tool-using agents** with limited, role-based access:
  1. **Demand and Inventory Agent** — analyses usage, stock, reservations, maintenance plans and forecasts.
  2. **Procurement and Part Search Agent** — searches catalogues, checks compatibility and lead times, compares suppliers and prepares draft options.
- A **coordinator workflow** combines results and routes uncertain or high-risk decisions to human review.

## Required ML/AI Features

- **Demand forecasting:** time-series or regression model for 7/30/90-day demand; compare with recent-average baseline and show forecast uncertainty.
- **Stock-out prediction:** estimate when usable stock falls below reorder level using forecast demand, reserved stock and confirmed incoming supply.
- **Over-inventory scoring:** HIGH/MEDIUM/LOW based on stock cover, usage/no-use period, open orders, criticality and obsolescence; explain contributing factors.
- **Intelligent part search:** embeddings/semantic similarity across part codes, descriptions, common names, machine models, supplier codes and plain-language requests; explain matches and require compatibility confirmation.
- **Supplier performance:** compare actual versus quoted lead time, delays, variation, price changes and fulfilment history.
- **Anomaly detection:** flag usage spikes, duplicate part records, unusual stock changes, abnormal prices and repeated emergency purchases.
- **What-if analysis:** change demand, lead time or order quantity and show impact on stock-out risk, excess stock and estimated cost.

## Evaluation Scenarios

Prepare at least **20 test cases**; record expected and actual results. Target at least **16 correct outcomes** with evidence. Human confirmation is valid where the data cannot support a safe decision.

- **Demand:** steady, seasonal/planned increase, sudden spike, new part with little history and no recent usage.
- **Inventory:** above/below reorder level, reserved stock, delayed incoming order, duplicate record and physical count mismatch.
- **Urgent purchase:** breakdown, regular supplier too late, alternate supplier available and no compatible part found.
- **Part search:** exact code, alternate supplier code, spelling variation, common name, similar but incompatible part and unclear machine model.
- **Excess stock:** no demand, critical low-use spare, multiple open orders, long lead time and possible obsolescence.
- **Policy:** order above approval limit, unapproved substitute, missing supplier terms, outdated rule and request for automatic ordering.

## Expected Output / Deliverables

Submit runnable code, setup instructions, sample files, architecture diagram, ML/forecasting method and test results. Demonstrate:
- Planned replenishment
- Urgent procurement
- HIGH over-inventory risk
- Part search where the first match is unsuitable

Show forecast inputs, reorder quantity, supplier comparison, risk score and reasons. Change one input (demand or lead time) and explain the result, model limitations and decisions requiring store/purchase team approval.

## Guardrails & Constraints

Use existing ML models or standard Python libraries and train only on supplied synthetic data; no large-scale training or live enterprise integration is expected. Use mock suppliers and keep orders within the demo. Do not make real purchases, expose confidential data or allow AI to approve substitutes or orders without authorised human approval.
