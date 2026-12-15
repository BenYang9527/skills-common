# 一、背景

**点检员**提交点检单时可填写完成期限，完成点检时逐项记录结果。<br>
**复核员**可通过或退回需复核的点检单。通过后，点检员才能开始点检。

**需求单**　https://example.org/inspections/18

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> pending_review: 提交且需复核
    draft --> in_progress: 提交且免复核
    pending_review --> in_progress: 复核通过
    pending_review --> draft: 复核退回
    in_progress --> completed: 提交点检结果
    draft --> canceled: 取消
    pending_review --> canceled: 取消
    in_progress --> canceled: 取消
```

# 二、库表变更

![点检库表变更，含点检单与明细、当前复核记录及动作记录的关系。](../../assets/examples/inspection-schema.png)

| **表** | **变更类型** | **变更内容** |
| :--- | :--- | :--- |
| **inspection** | 修改 | 新增 **due_date**，为空表示未设完成期限 |
| **inspection_item** | 新增 | **inspection_id** 关联 **inspection.id**，同一单内 **item_code** 唯一<br>**result** 取 **pass** 或 **fail** |

**inspection_review** 只保存最近一次复核结论，历次操作通过 **inspection_action** 查询。

# 三、接口变更

**完整接口文档**　https://example.org/inspections/api

## 3.1 前后端接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **SubmitInspection** | 请求字段新增 + 业务规则调整 | 新增可选 **due_date**，格式 **YYYY-MM-DD**<br>未传不设期限，空串或无效日期拒绝提交 | **status** 新增 **pending_review**（待复核）<br>免复核仍返回 **in_progress**（点检中） | 仅草稿可提交<br>读取复核规则失败时，保留草稿，不按免复核处理 |
| **ReviewInspection** | 新接口 | **inspection_id**、**decision**（**pass** 通过、**return** 退回） | **status**　通过为 **in_progress**，退回为 **draft** | 仅待复核的点检单可操作 |
| **SubmitInspectionResults** | 新接口 | **inspection_id**、非空 **items**<br>每项传 **item_code** 和 **result**（**pass** 或 **fail**） | **inspection_id**、**status**（**completed**） | 仅点检中可提交，同一单内检查项编号不能重复<br>任一项写入失败，整单回滚，仍为点检中 |
| **ListInspectionItems** | 新接口 | **inspection_id** | **items**，每项含 **id**、**item_code**、**result** | 没有逐项记录的旧单返回空列表 |
| **CancelInspection** | 业务规则调整 | - | - | 草稿、待复核和点检中均可取消，已完成不可取消 |
| **FinishInspectionLegacy** | 接口删除 | - | - | 调用方迁至 **SubmitInspectionResults** 后下线 |

## 3.2 内部接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **GetReviewPolicy** | 新接口 | **equipment_id** | **requires_review**，是否需要复核 | 由设备规则服务提供。读取失败则提交失败，点检单保留草稿状态 |

# 四、核心流程变化

## 4.1 提交与复核

### 无需复核的点检

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    participant S as 点检服务
    participant P as 设备规则服务
    participant D as 点检数据库

    U->>S: SubmitInspection（inspection_id, due_date）
    break 已传 due_date 且日期无效（含空串）
        S-->>U: 拒绝提交，不修改点检单
    end
    S->>D: 查询点检单状态及设备编号
    D-->>S: status, equipment_id
    break 状态不是 draft
        S-->>U: 状态冲突
    end
    S->>P: GetReviewPolicy（equipment_id）
    alt 规则读取成功
        P-->>S: requires_review = false
        S->>D: 校验草稿，保存期限和 in_progress 状态
        D-->>S: 提交成功
        S-->>U: in_progress
    else 规则读取失败
        P-->>S: 查询失败
        S-->>U: 提交失败，保留草稿
    end
```

### 需要复核的点检

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    actor R as 复核员
    participant S as 点检服务
    participant P as 设备规则服务
    participant D as 点检数据库

    U->>S: SubmitInspection（inspection_id, due_date）
    break 已传 due_date 且日期无效（含空串）
        S-->>U: 拒绝提交，不修改点检单
    end
    S->>D: 查询点检单状态及设备编号
    D-->>S: status, equipment_id
    break 状态不是 draft
        S-->>U: 状态冲突
    end
    S->>P: GetReviewPolicy（equipment_id）
    alt 规则读取成功
        P-->>S: requires_review = true
        S->>D: 校验草稿，保存期限和 pending_review 状态
        D-->>S: 提交成功
        S-->>U: pending_review
        R->>S: ReviewInspection（inspection_id, decision）
        S->>D: 开启事务，锁定点检单并读取当前状态
        D-->>S: status
        break 状态不是 pending_review
            S->>D: 结束事务
            S-->>R: 状态冲突
        end
        alt 复核通过
            S->>D: 保存复核结果，状态改为 in_progress 并提交
            D-->>S: 提交成功
            S-->>R: in_progress
        else 复核退回
            S->>D: 保存复核结果，状态改为 draft 并提交
            D-->>S: 提交成功
            S-->>R: draft
        end
    else 规则读取失败
        P-->>S: 查询失败
        S-->>U: 提交失败，保留草稿
    end
```

## 4.2 提交点检结果

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    participant S as 点检服务
    participant D as 点检数据库

    U->>S: SubmitInspectionResults（inspection_id, items）
    S->>D: 开启事务并锁定点检单
    alt 状态为 in_progress
        S->>D: 同一事务内写入全部明细并更新状态
        alt 全部写入成功
            D-->>S: 事务提交成功
            S-->>U: completed
        else 任一写入失败
            D-->>S: 事务回滚，状态仍为 in_progress
            S-->>U: 提交失败
        end
    else 状态不允许提交
        S->>D: 结束事务
        S-->>U: 状态冲突
    end
```

## 4.3 取消点检

**取消与提交结果同时发生时**，两者锁定同一张点检单。先成功的操作生效，后一个操作返回状态冲突。

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    participant S as 点检服务
    participant D as 点检数据库

    U->>S: CancelInspection（inspection_id）
    S->>D: 开启事务并锁定点检单
    alt 草稿、待复核或点检中
        S->>D: 更新状态为 canceled
        D-->>S: 提交成功
        S-->>U: 成功
    else 状态不允许取消
        S->>D: 结束事务
        S-->>U: 状态冲突
    end
```

# 五、兼容性

先新增 **inspection_item** 和可空列 **inspection.due_date**，再上线新接口。

旧点检单不补录完成期限和明细。点检中的旧单可以直接通过 **SubmitInspectionResults** 提交逐项结果。
