# EvalTrace 检索回归诊断

本报告按文档级 Hit@1 比较两次运行。阶段判断依据输入轨迹生成。

| 运行 | 标识 | 来源 | 样本数 |
| --- | --- | --- | ---: |
| 基线 | adaptive-rag-r65-diagnosis15-baseline | 真实运行 | 15 |
| 对照 | adaptive-rag-r65-diagnosis15-injected | 故障注入 | 15 |

## 运行可比性

可进行逐样本比较。

## 样本概览

退化 9 条，改善 0 条，Hit@1 不变 3 条，证据不足 3 条。

Hit@1 不变时，其他相关文档仍可能发生名次变化。

## r005 · 召回阶段退化

问题　数码保修多长时间

金标文档　warranty

基线首位为金标，对照运行在进入精排前已经缺少全部金标文档。具体根因需进一步取证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | warranty → installment\_huabei → warranty\_jewelry → payment\_methods → return\_policy → shipping\_cod → handoff\_hours | installment\_huabei → warranty\_jewelry → payment\_methods → return\_policy → shipping\_cod → handoff\_hours |
| 精排后文档 | warranty → warranty\_jewelry → return\_policy → handoff\_hours | warranty\_jewelry → return\_policy → handoff\_hours |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | warranty\_1f88fd5f\_00 (warranty) | installment\_huabei\_55f3f6f1\_02 (installment\_huabei) |
| 2 | installment\_huabei\_55f3f6f1\_02 (installment\_huabei) | warranty\_jewelry\_579c96b6\_01 (warranty\_jewelry) |
| 3 | warranty\_jewelry\_579c96b6\_01 (warranty\_jewelry) | payment\_methods\_82a85cb2\_02 (payment\_methods) |
| 4 | payment\_methods\_82a85cb2\_02 (payment\_methods) | return\_policy\_2f2e66b9\_04 (return\_policy) |
| 5 | return\_policy\_2f2e66b9\_04 (return\_policy) | shipping\_cod\_9a3c8717\_03 (shipping\_cod) |
| 6 | shipping\_cod\_9a3c8717\_03 (shipping\_cod) | warranty\_jewelry\_579c96b6\_02 (warranty\_jewelry) |
| 7 | warranty\_jewelry\_579c96b6\_02 (warranty\_jewelry) | handoff\_hours\_2d7a34e9\_02 (handoff\_hours) |
| 8 | handoff\_hours\_2d7a34e9\_02 (handoff\_hours) | 缺少或无效记录 |

## r007 · 召回阶段退化

问题　订单多久不支付会取消

金标文档　faq

基线首位为金标，对照运行在进入精排前已经缺少全部金标文档。具体根因需进一步取证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | live\_presale → faq → gift\_card → shipping\_split → return\_custom → promo\_stacking → shipping\_remote → shipping\_address | live\_presale → gift\_card → shipping\_split → return\_custom → promo\_stacking → shipping\_remote → shipping\_address |
| 精排后文档 | faq → promo\_stacking → shipping\_split → shipping\_address → live\_presale | promo\_stacking → shipping\_split → shipping\_address → live\_presale |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | live\_presale\_2eba858e\_02 (live\_presale) | live\_presale\_2eba858e\_02 (live\_presale) |
| 2 | faq\_1021b2da\_00 (faq) | gift\_card\_25ceb666\_03 (gift\_card) |
| 3 | gift\_card\_25ceb666\_03 (gift\_card) | shipping\_split\_5cae1477\_02 (shipping\_split) |
| 4 | shipping\_split\_5cae1477\_02 (shipping\_split) | return\_custom\_d31491b4\_02 (return\_custom) |
| 5 | return\_custom\_d31491b4\_02 (return\_custom) | promo\_stacking\_a3820716\_03 (promo\_stacking) |
| 6 | promo\_stacking\_a3820716\_03 (promo\_stacking) | shipping\_remote\_104aa5d1\_03 (shipping\_remote) |
| 7 | shipping\_remote\_104aa5d1\_03 (shipping\_remote) | shipping\_address\_7242689a\_01 (shipping\_address) |
| 8 | shipping\_address\_7242689a\_01 (shipping\_address) | 缺少或无效记录 |

## r010 · 召回阶段退化

问题　夜间能不能审核退款

金标文档　faq

基线首位为金标，对照运行在进入精排前已经缺少全部金标文档。具体根因需进一步取证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | faq → points\_expiry → return\_food → gift\_card → return\_policy → price\_protect → handoff\_hours → shipping\_remote | points\_expiry → return\_food → gift\_card → return\_policy → price\_protect → handoff\_hours → shipping\_remote |
| 精排后文档 | faq → return\_policy → return\_food → handoff\_hours → price\_protect | return\_policy → return\_food → handoff\_hours → price\_protect |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | faq\_1021b2da\_03 (faq) | points\_expiry\_52095870\_01 (points\_expiry) |
| 2 | points\_expiry\_52095870\_01 (points\_expiry) | return\_food\_287bf71d\_03 (return\_food) |
| 3 | return\_food\_287bf71d\_03 (return\_food) | gift\_card\_25ceb666\_03 (gift\_card) |
| 4 | gift\_card\_25ceb666\_03 (gift\_card) | return\_policy\_2f2e66b9\_03 (return\_policy) |
| 5 | return\_policy\_2f2e66b9\_03 (return\_policy) | price\_protect\_f0bf249d\_03 (price\_protect) |
| 6 | price\_protect\_f0bf249d\_03 (price\_protect) | handoff\_hours\_2d7a34e9\_01 (handoff\_hours) |
| 7 | handoff\_hours\_2d7a34e9\_01 (handoff\_hours) | shipping\_remote\_104aa5d1\_01 (shipping\_remote) |
| 8 | shipping\_remote\_104aa5d1\_01 (shipping\_remote) | 缺少或无效记录 |

## r011 · 精排阶段退化

问题　拆封的数码产品能无理由退吗

金标文档　return\_policy

有序候选片段相同，对照运行的首位从金标变为非金标。具体排序原因需定向复跑验证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | return\_policy → faq → invoice\_vat → shipping\_cod → shipping\_remote → return\_food → warranty\_battery | return\_policy → faq → invoice\_vat → shipping\_cod → shipping\_remote → return\_food → warranty\_battery |
| 精排后文档 | return\_policy → shipping\_cod → return\_food → shipping\_remote | shipping\_cod → return\_food → shipping\_remote → return\_policy |

有序片段输入一致。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | return\_policy\_2f2e66b9\_05 (return\_policy) | return\_policy\_2f2e66b9\_05 (return\_policy) |
| 2 | faq\_1021b2da\_02 (faq) | faq\_1021b2da\_02 (faq) |
| 3 | return\_policy\_2f2e66b9\_01 (return\_policy) | return\_policy\_2f2e66b9\_01 (return\_policy) |
| 4 | invoice\_vat\_d600f1a3\_03 (invoice\_vat) | invoice\_vat\_d600f1a3\_03 (invoice\_vat) |
| 5 | shipping\_cod\_9a3c8717\_03 (shipping\_cod) | shipping\_cod\_9a3c8717\_03 (shipping\_cod) |
| 6 | shipping\_remote\_104aa5d1\_02 (shipping\_remote) | shipping\_remote\_104aa5d1\_02 (shipping\_remote) |
| 7 | return\_food\_287bf71d\_02 (return\_food) | return\_food\_287bf71d\_02 (return\_food) |
| 8 | warranty\_battery\_a9dec946\_02 (warranty\_battery) | warranty\_battery\_a9dec946\_02 (warranty\_battery) |

## r013 · 精排阶段退化

问题　超过7天又没有质量问题能退吗

金标文档　return\_policy

有序候选片段相同，对照运行的首位从金标变为非金标。具体排序原因需定向复跑验证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | return\_policy → gift\_card → return\_custom → handoff\_hours → shipping\_cod → payment\_methods → cross\_border → return\_food | return\_policy → gift\_card → return\_custom → handoff\_hours → shipping\_cod → payment\_methods → cross\_border → return\_food |
| 精排后文档 | return\_policy → cross\_border → shipping\_cod → return\_custom → return\_food | cross\_border → shipping\_cod → return\_custom → return\_food → return\_policy |

有序片段输入一致。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | return\_policy\_2f2e66b9\_04 (return\_policy) | return\_policy\_2f2e66b9\_04 (return\_policy) |
| 2 | gift\_card\_25ceb666\_02 (gift\_card) | gift\_card\_25ceb666\_02 (gift\_card) |
| 3 | return\_custom\_d31491b4\_02 (return\_custom) | return\_custom\_d31491b4\_02 (return\_custom) |
| 4 | handoff\_hours\_2d7a34e9\_03 (handoff\_hours) | handoff\_hours\_2d7a34e9\_03 (handoff\_hours) |
| 5 | shipping\_cod\_9a3c8717\_03 (shipping\_cod) | shipping\_cod\_9a3c8717\_03 (shipping\_cod) |
| 6 | payment\_methods\_82a85cb2\_02 (payment\_methods) | payment\_methods\_82a85cb2\_02 (payment\_methods) |
| 7 | cross\_border\_60f6605a\_02 (cross\_border) | cross\_border\_60f6605a\_02 (cross\_border) |
| 8 | return\_food\_287bf71d\_03 (return\_food) | return\_food\_287bf71d\_03 (return\_food) |

## r014 · 精排阶段退化

问题　贴身服饰洗了还能退吗

金标文档　return\_policy

有序候选片段相同，对照运行的首位从金标变为非金标。具体排序原因需定向复跑验证。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | return\_policy → payment\_methods → packaging\_gift → refund\_timeline → return\_apparel → account\_security → live\_presale → promo\_stacking | return\_policy → payment\_methods → packaging\_gift → refund\_timeline → return\_apparel → account\_security → live\_presale → promo\_stacking |
| 精排后文档 | return\_policy → return\_apparel → packaging\_gift → refund\_timeline → live\_presale | return\_apparel → packaging\_gift → refund\_timeline → live\_presale → return\_policy |

有序片段输入一致。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | return\_policy\_2f2e66b9\_05 (return\_policy) | return\_policy\_2f2e66b9\_05 (return\_policy) |
| 2 | payment\_methods\_82a85cb2\_01 (payment\_methods) | payment\_methods\_82a85cb2\_01 (payment\_methods) |
| 3 | packaging\_gift\_89a65515\_03 (packaging\_gift) | packaging\_gift\_89a65515\_03 (packaging\_gift) |
| 4 | refund\_timeline\_dbf0b0cb\_03 (refund\_timeline) | refund\_timeline\_dbf0b0cb\_03 (refund\_timeline) |
| 5 | return\_apparel\_bef262ac\_01 (return\_apparel) | return\_apparel\_bef262ac\_01 (return\_apparel) |
| 6 | account\_security\_afb16737\_03 (account\_security) | account\_security\_afb16737\_03 (account\_security) |
| 7 | live\_presale\_2eba858e\_01 (live\_presale) | live\_presale\_2eba858e\_01 (live\_presale) |
| 8 | promo\_stacking\_a3820716\_02 (promo\_stacking) | promo\_stacking\_a3820716\_02 (promo\_stacking) |

## r015 · Hit@1 退化，阶段未定

问题　江浙沪多久发货

金标文档　shipping

金标仍在候选中，但有序精排输入变化，现有证据无法单独归因给精排。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | shipping\_address → shipping → gift\_card → shipping\_cod → shipping\_remote → shipping\_split | shipping\_split → shipping\_remote → shipping → shipping\_cod → gift\_card → shipping\_address |
| 精排后文档 | shipping → shipping\_cod → shipping\_address → shipping\_split | shipping\_cod → shipping\_address → shipping\_split → shipping |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | shipping\_address\_7242689a\_03 (shipping\_address) | shipping\_split\_5cae1477\_02 (shipping\_split) |
| 2 | shipping\_6c5f3232\_00 (shipping) | shipping\_remote\_104aa5d1\_03 (shipping\_remote) |
| 3 | gift\_card\_25ceb666\_02 (gift\_card) | shipping\_6c5f3232\_02 (shipping) |
| 4 | shipping\_cod\_9a3c8717\_01 (shipping\_cod) | shipping\_remote\_104aa5d1\_00 (shipping\_remote) |
| 5 | shipping\_remote\_104aa5d1\_00 (shipping\_remote) | shipping\_cod\_9a3c8717\_01 (shipping\_cod) |
| 6 | shipping\_6c5f3232\_02 (shipping) | gift\_card\_25ceb666\_02 (gift\_card) |
| 7 | shipping\_remote\_104aa5d1\_03 (shipping\_remote) | shipping\_6c5f3232\_00 (shipping) |
| 8 | shipping\_split\_5cae1477\_02 (shipping\_split) | shipping\_address\_7242689a\_03 (shipping\_address) |

## r016 · Hit@1 退化，阶段未定

问题　新疆要多久能到

金标文档　shipping

金标仍在候选中，但有序精排输入变化，现有证据无法单独归因给精排。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | shipping → pickup\_return → shipping\_address → logistics\_exception → live\_presale → warranty\_battery → return\_custom | return\_custom → warranty\_battery → live\_presale → shipping\_address → logistics\_exception → pickup\_return → shipping |
| 精排后文档 | shipping → shipping\_address → warranty\_battery → pickup\_return | shipping\_address → warranty\_battery → pickup\_return → shipping |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | shipping\_6c5f3232\_00 (shipping) | return\_custom\_d31491b4\_01 (return\_custom) |
| 2 | pickup\_return\_d230b6de\_03 (pickup\_return) | warranty\_battery\_a9dec946\_01 (warranty\_battery) |
| 3 | shipping\_address\_7242689a\_01 (shipping\_address) | live\_presale\_2eba858e\_03 (live\_presale) |
| 4 | logistics\_exception\_b97f65d5\_02 (logistics\_exception) | shipping\_address\_7242689a\_02 (shipping\_address) |
| 5 | shipping\_address\_7242689a\_02 (shipping\_address) | logistics\_exception\_b97f65d5\_02 (logistics\_exception) |
| 6 | live\_presale\_2eba858e\_03 (live\_presale) | shipping\_address\_7242689a\_01 (shipping\_address) |
| 7 | warranty\_battery\_a9dec946\_01 (warranty\_battery) | pickup\_return\_d230b6de\_03 (pickup\_return) |
| 8 | return\_custom\_d31491b4\_01 (return\_custom) | shipping\_6c5f3232\_00 (shipping) |

## r017 · Hit@1 退化，阶段未定

问题　偏远附加费多少钱

金标文档　shipping

金标仍在候选中，但有序精排输入变化，现有证据无法单独归因给精排。

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | shipping → coupons → shipping\_split → shipping\_remote → complaint\_sla → shipping\_address → exchange\_size | exchange\_size → shipping\_address → complaint\_sla → shipping\_remote → shipping\_split → coupons → shipping |
| 精排后文档 | shipping → coupons → shipping\_remote → shipping\_address | coupons → shipping\_remote → shipping\_address → shipping |

有序片段输入存在变化。

| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |
| ---: | --- | --- |
| 1 | shipping\_6c5f3232\_01 (shipping) | exchange\_size\_216f0802\_03 (exchange\_size) |
| 2 | coupons\_2d68704d\_02 (coupons) | shipping\_address\_7242689a\_01 (shipping\_address) |
| 3 | coupons\_2d68704d\_01 (coupons) | complaint\_sla\_f6fe97f8\_01 (complaint\_sla) |
| 4 | shipping\_split\_5cae1477\_03 (shipping\_split) | shipping\_remote\_104aa5d1\_00 (shipping\_remote) |
| 5 | shipping\_remote\_104aa5d1\_00 (shipping\_remote) | shipping\_split\_5cae1477\_03 (shipping\_split) |
| 6 | complaint\_sla\_f6fe97f8\_01 (complaint\_sla) | coupons\_2d68704d\_01 (coupons) |
| 7 | shipping\_address\_7242689a\_01 (shipping\_address) | coupons\_2d68704d\_02 (coupons) |
| 8 | exchange\_size\_216f0802\_03 (exchange\_size) | shipping\_6c5f3232\_01 (shipping) |

## r022 · 证据不足

问题　保修检测要多久

金标文档　warranty

精排输入片段记录缺失、格式无效

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | warranty → logistics\_exception → warranty\_battery → installment\_huabei → promo\_stacking → warranty\_jewelry → gift\_card | warranty → logistics\_exception → warranty\_battery → installment\_huabei → promo\_stacking → warranty\_jewelry → gift\_card |
| 精排后文档 | warranty → warranty\_battery → warranty\_jewelry → logistics\_exception | warranty → warranty\_battery → warranty\_jewelry → logistics\_exception |

有序片段记录缺失，需补充后核对精排输入。

## r024 · 证据不足

问题　新客券能和品类券叠加吗

金标文档　coupons

精排输入片段记录缺失、格式无效

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | coupons → missing\_wrong\_item → promo\_stacking → account\_security → return\_custom → return\_apparel | coupons → missing\_wrong\_item → promo\_stacking → account\_security → return\_custom → return\_apparel |
| 精排后文档 | coupons → promo\_stacking → return\_custom → missing\_wrong\_item | coupons → promo\_stacking → return\_custom → missing\_wrong\_item |

有序片段记录缺失，需补充后核对精排输入。

## r028 · 证据不足

问题　退款原路返回多久到账

金标文档　return\_policy

精排输入片段记录缺失、格式无效

| 证据（从前到后） | 基线 | 对照 |
| --- | --- | --- |
| 精排前文档 | price\_protect → return\_policy → privacy\_cs → refund\_timeline → membership\_plus → exchange\_size → repair\_onsite → shipping | price\_protect → return\_policy → privacy\_cs → refund\_timeline → membership\_plus → exchange\_size → repair\_onsite → shipping |
| 精排后文档 | return\_policy → refund\_timeline → price\_protect → exchange\_size → privacy\_cs | return\_policy → refund\_timeline → price\_protect → exchange\_size → privacy\_cs |

有序片段记录缺失，需补充后核对精排输入。
