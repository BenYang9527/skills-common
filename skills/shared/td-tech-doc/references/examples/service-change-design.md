# 一、背景

设备点检新增完成期限和逐项结果；需要复核的设备先复核再点检。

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
| **inspection** | 修改 | 新增可空的完成期限 **due_date** |
| **inspection_item** | 新增 | 点检明细；单内 **item_code** 唯一，**result** 取 **pass** 或 **fail** |

**inspection_review** 保存最近一次复核结论；**inspection_action** 保存动作历史。

# 三、接口变更

## 3.1 前后端接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **SubmitInspection** | 请求字段新增 + 业务规则调整 | 新增可选 **due_date**，格式 **YYYY-MM-DD** | **免复核**：**status** 为 **in_progress**；<br>**需复核**：**status** 为 **pending_review** | 仅草稿可提交 |
| **ReviewInspection** | 新接口 | **inspection_id**、**decision**：**pass** 或 **return** | **status**：通过为 **in_progress**，退回为 **draft** | 仅待复核点检单可操作 |
| **SubmitInspectionResults** | 新接口 | **inspection_id**、**items**；每项含 **item_code**、**result** | **inspection_id**、**status** | 仅 **in_progress** 可提交；**items** 至少一项 |
| **ListInspectionItems** | 新接口 | **inspection_id** | **items**：每项含 **id**、**item_code**、**result** | 历史点检单无明细时返回空列表 |
| **CancelInspection** | 业务规则调整 | - | - | 草稿、待复核和点检中的点检单可取消 |
| **FinishInspectionLegacy** | 接口删除 | - | - | 调用方迁移至 **SubmitInspectionResults** 后下线 |

## 3.2 内部接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **GetReviewPolicy** | 新接口 | **equipment_id** | **requires_review**：是否需要复核 | 提交点检单时调用；读取失败则提交失败 |

# 四、核心流程变化

## 4.1 提交与复核

### 无需复核的点检

点检服务根据设备规则提交点检单，**免复核**时进入点检中。

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    participant S as 点检服务
    participant P as 设备规则服务
    participant D as 点检数据库

    U->>S: SubmitInspection（inspection_id, due_date）
    S->>D: 查询点检单及设备编号
    D-->>S: equipment_id
    S->>P: GetReviewPolicy（equipment_id）
    alt 规则读取成功
        P-->>S: requires_review = false
        S->>D: 校验草稿，保存期限和 in_progress 状态
        D-->>S: 提交成功
        S-->>U: in_progress
    else 规则读取失败
        P-->>S: 查询失败
        S-->>U: 提交失败
    end
```

### 需要复核的点检

**需复核**时进入待复核；通过后开始点检，退回后回到草稿。

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    actor R as 复核员
    participant S as 点检服务
    participant P as 设备规则服务
    participant D as 点检数据库

    U->>S: SubmitInspection（inspection_id, due_date）
    S->>D: 查询点检单及设备编号
    D-->>S: equipment_id
    S->>P: GetReviewPolicy（equipment_id）
    alt 规则读取成功
        P-->>S: requires_review = true
        S->>D: 校验草稿，保存期限和 pending_review 状态
        D-->>S: 提交成功
        S-->>U: pending_review
        R->>S: ReviewInspection（inspection_id, decision）
        S->>D: 锁定点检单并校验待复核状态
        alt 复核通过
            S->>D: 保存复核结果，状态改为 in_progress
            D-->>S: 提交成功
            S-->>R: in_progress
        else 复核退回
            S->>D: 保存复核结果，状态改为 draft
            D-->>S: 提交成功
            S-->>R: draft
        end
    else 规则读取失败
        P-->>S: 查询失败
        S-->>U: 提交失败
    end
```

## 4.2 提交点检结果

逐项结果和完成状态在**同一事务**中保存。

```mermaid
sequenceDiagram
    autonumber
    actor U as 点检员
    participant S as 点检服务
    participant D as 点检数据库

    U->>S: SubmitInspectionResults（inspection_id, items）
    S->>D: 开启事务并锁定点检单
    alt 状态为 in_progress
        S->>D: 写入明细并更新状态为 completed
        D-->>S: 提交成功
        S-->>U: completed
    else 状态不允许提交
        S->>D: 结束事务
        S-->>U: 状态冲突
    end
```

## 4.3 取消点检

取消与提交结果锁定同一张点检单，按先提交的状态处理。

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

已有点检单的 **due_date** 为空，查询明细时返回空列表；旧完成接口待调用方迁移后删除。

部署时先新增表和可空字段，再上线新接口。
