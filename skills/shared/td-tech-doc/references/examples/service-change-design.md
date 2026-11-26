# 一、背景

设备点检支持完成期限和逐项结果。需要复核的设备先复核再点检。点检结果仍按设备和点检单归档。

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> pending_review: 提交并需复核
    draft --> in_progress: 提交且免复核
    pending_review --> in_progress: 复核通过
    pending_review --> draft: 退回修改
    in_progress --> completed: 提交点检结果
    draft --> canceled: 取消
    pending_review --> canceled: 取消
    in_progress --> canceled: 取消
```

# 二、库表变更

![点检库表变更，含点检单与明细、当前复核记录及动作记录的关系。](../../assets/examples/inspection-schema.png)

| **表** | **变更类型** | **变更内容** |
| :--- | :--- | :--- |
| **inspection** | 修改 | 新增完成期限 **due_date**，可为空。 |
| **inspection_item** | 新增 | + **检查项** 单内 **item_code** 唯一。<br>+ **检查结果** **result** 取 **pass** 或 **fail**。 |

**inspection_review** 保存最近一次复核结论，**inspection_action** 保存动作历史。提交结果时，明细和点检完成状态在同一事务写入。

# 三、接口变更

## 3.1 前后端接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **SubmitInspection** | 请求字段新增 + 业务规则调整 | 新增可选 **due_date**，格式 **YYYY-MM-DD**。 | + **免复核** **status** 为 **in_progress**。<br>+ **需复核** **status** 为 **pending_review**。 | 仅草稿可提交。 |
| **SubmitInspectionResults** | 新接口 | **items** 至少一项，每项传 **item_code** 和 **result**。 | **inspection_id**、**status = completed**。 | 仅 **in_progress** 可提交结果。 |
| **ListInspectionItems** | 新接口 | **inspection_id**。 | **items** 每项含 **id、item_code、result**。 | 历史点检单无明细时返回空列表。 |
| **FinishInspectionLegacy** | 接口删除 | — | — | + **替代接口** **SubmitInspectionResults**。<br>+ **下线条件** 旧调用全部迁移。 |

## 3.2 内部接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **GetReviewPolicy** | 新接口 | **equipment_id**。 | **requires_review** 布尔值。 | + **调用时机** 提交点检单时。<br>+ **失败处理** 保留草稿。 |

# 四、核心流程变化

## 4.1 提交与复核

### 无需复核的点检

提交时读取设备规则并保存完成期限，将点检单置为 **in_progress**。

### 需要复核的点检

提交后置为 **pending_review**。复核通过进入 **in_progress**，退回则恢复为 **draft**。设备规则读取失败时保留原草稿。

## 4.2 提交点检结果

```mermaid
sequenceDiagram
    actor U as 点检员
    participant S as 点检服务
    participant D as 数据库

    U->>S: 提交点检单和检查结果
    S->>D: 开启事务并锁定点检单
    alt 状态为 in_progress
        S->>D: 批量写入 inspection_item
        S->>D: 更新 inspection.status 为 completed
        D-->>S: 提交事务
        S-->>U: 返回完成状态
    else 状态不允许提交
        S->>D: 结束事务
        S-->>U: 返回状态冲突
    end
```

## 4.3 取消点检

草稿、待复核和点检中的记录可取消。取消与提交结果锁定同一张点检单，后到请求按已经写入的状态处理。

# 五、兼容性

已有记录的 **due_date** 为空，查询明细时返回空列表。部署先新增表和可空字段，再上线新接口。旧完成接口待调用迁移后删除。
