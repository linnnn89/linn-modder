from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

CATALOG_SCHEMA = "kkchara.live-workflow-catalog.v1"
DOMAIN_ORDER = ("HEAD", "CLOTHING", "RENDERING")
CLOTHING_STAGE_ORDER = ("P0", "P1", "P2", "P3", "P4.1", "P4.2", "P5")


@dataclass(frozen=True)
class WorkflowFeature:
    feature_id: str
    domain: str
    stage: str
    order: int
    label_en: str
    label_zh: str
    description: str
    operator_id: str | None = None
    execution: str = "BLENDER"
    mutates_runtime: bool = False


FEATURES = (
    WorkflowFeature(
        "head.cut-prefit", "HEAD", "H03", 5,
        "Quick native head fit for cutting", "头模切割前快速求解",
        "Optional Maker native-slider and ABMX fit with protected neck, complete export and original-card restoration.",
        "kkchara.head_cut_fit", "GAME_BRIDGE", True,
    ),
    WorkflowFeature(
        "head.import-cut-prefit", "HEAD", "H03", 6,
        "Import prefit head and pupil engineering files", "导入计算头部与独立瞳孔",
        "Import a fit result into a new collection; keep all native head components and export separate pupils.",
        "kkchara.import_head_cut_fit",
    ),
    WorkflowFeature(
        "head.capture-runtime",
        "HEAD",
        "H0",
        10,
        "Capture runtime head and hair",
        "捕获运行时头模与头发",
        "Read-only Maker capture with renderer, material, bone and matrix provenance.",
        "kkchara.capture_head_hair",
        "GAME_BRIDGE",
    ),
    WorkflowFeature(
        "head.import-runtime",
        "HEAD",
        "H0",
        20,
        "Import latest head capture",
        "导入最近头模捕获",
        "Import the latest hash-verified head/hair capture into Blender.",
        "kkchara.import_head_hair_capture",
    ),
    WorkflowFeature(
        "head.fit-residual",
        "HEAD",
        "H1",
        30,
        "Fit protected head residual",
        "拟合受保护头模残差",
        "Bounded residual fitting that preserves expression and facial interfaces.",
        "kkchara.fit_headmod_residual",
    ),
    WorkflowFeature(
        "head.prepare-materials",
        "HEAD",
        "H2",
        40,
        "Prepare head materials",
        "准备头模材质",
        "Prepare versioned face/eye material assets without overwriting source files.",
        "kkchara.prepare_afu_headmod_materials",
    ),
    WorkflowFeature(
        "clothes.p0-capture-authority",
        "CLOTHING",
        "P0",
        100,
        "Capture selected body authority",
        "捕获选定素体 Authority",
        "Capture the selected OptimalBody or standard-body route; the route must be explicit.",
        "kkchara.capture_tpose",
        "GAME_BRIDGE",
    ),
    WorkflowFeature(
        "clothes.p1-fit",
        "CLOTHING",
        "P1",
        110,
        "Fit clothing geometry",
        "P1 衣物几何拟合",
        "Geometry-only fit against the P0 body authority.",
        "kkchara.fit_clothing_to_body",
    ),
    WorkflowFeature(
        "clothes.p2-rig-contract",
        "CLOTHING",
        "P2",
        120,
        "Audit native rig and garment auxiliaries",
        "P2 原生骨架与衣物动骨审计",
        "Contract gate: keep the selected body skeleton and current-garment auxiliaries only.",
        execution="CONTRACT_EXTERNAL",
    ),
    WorkflowFeature(
        "clothes.p3-transfer-weights",
        "CLOTHING",
        "P3",
        130,
        "Transfer P0 body weights",
        "P3 传递 P0 素体权重",
        "Transfer from the same P0 surface/weight authority while preserving garment auxiliaries.",
        "kkchara.transfer_clothing_weights",
    ),
    WorkflowFeature(
        "clothes.p3-mmd-gate",
        "CLOTHING",
        "P3",
        140,
        "Run complete MMD validation",
        "P3 完整 MMD 验收",
        "Cross-domain rendering gate using original materials, visible body and physics OFF.",
        "kkchara.validate_mmd_job",
        "RENDERING_GATE",
    ),
    WorkflowFeature(
        "clothes.p41-export-contract",
        "CLOTHING",
        "P4.1",
        150,
        "FBX and payload contract",
        "P4.1 FBX 与 Payload 合同",
        "Deployment FBX gate: Armature/p_cf_body_00/cf_j_root, ImportedMesh/M_Body, ImportedTextures, one-time axis/scale boundary and no leaf bones.",
        execution="CONTRACT_EXTERNAL",
    ),
    WorkflowFeature(
        "clothes.p41-generate-structure",
        "CLOTHING",
        "P4.1",
        155,
        "Build from a complete same-category tutorial template",
        "从完整同槽位教程模板构建",
        (
            "Clone the complete same-category Object Tree into an empty template, replace cf_j_root, "
            "import current M_Body and ImportedTextures, bind materials/submeshes, then calculate normals/tangents."
        ),
        "kkchara.prepare_p4_tutorial_job",
        execution="SB3_EXTERNAL",
    ),
    WorkflowFeature(
        "clothes.p42-runtime-contract",
        "CLOTHING",
        "P4.2",
        160,
        "Bind template lifecycle components to current Renderers",
        "绑定模板生命周期组件到当前 Renderer",
        (
            "Bind ChaClothesComponent/ChaAccessoryComponent/ChaCustomHairComponent arrays by current "
            "Renderer paths and fresh PathIDs; P4.2 does not create implants or DynamicBone."
        ),
        "kkchara.run_p4_tutorial_job",
        execution="SB3_EXTERNAL",
    ),
    WorkflowFeature(
        "clothes.p5-dynamics-contract",
        "CLOTHING",
        "P5",
        170,
        "Tutorial implant and source-derived dynamics",
        "教程接骨与源行为推导动骨",
        "One BoneImplantProcess per independent current-garment auxiliary root; DynamicBone is an optional source-derived subset after an implant-only fresh audit.",
        "kkchara.prepare_p5_tutorial_job",
        execution="SB3_EXTERNAL",
    ),
    WorkflowFeature(
        "rendering.mmd-validate",
        "RENDERING",
        "P3-VALIDATION",
        200,
        "Validate MMD render job",
        "校验 MMD 渲染作业",
        "Validate pinned inputs, VMD camera inventory, objects and fail-if-exists outputs.",
        "kkchara.validate_mmd_job",
    ),
    WorkflowFeature(
        "rendering.mmd-run",
        "RENDERING",
        "P3-VALIDATION",
        210,
        "Render complete MMD review video",
        "渲染完整 MMD 验收视频",
        "Render the declared full range with original garment materials and visible body.",
        "kkchara.run_mmd_job",
    ),
    WorkflowFeature(
        "rendering.material-restore",
        "RENDERING",
        "POST-STRUCTURE",
        220,
        "Restore runtime material appearance",
        "恢复游戏材质表现",
        "Rendering lane after structural and material-handoff evidence is frozen.",
        execution="CONTRACT_EXTERNAL",
    ),
)


def validate_catalog(features: Iterable[WorkflowFeature] = FEATURES) -> tuple[WorkflowFeature, ...]:
    rows = tuple(features)
    identifiers: set[str] = set()
    order_keys: set[tuple[str, int]] = set()
    for feature in rows:
        if feature.domain not in DOMAIN_ORDER:
            raise ValueError(f"Unknown workflow domain: {feature.domain}")
        if feature.domain == "CLOTHING" and feature.stage not in CLOTHING_STAGE_ORDER:
            raise ValueError(f"Unknown clothing stage: {feature.stage}")
        if feature.feature_id in identifiers:
            raise ValueError(f"Duplicate workflow feature id: {feature.feature_id}")
        key = (feature.domain, feature.order)
        if key in order_keys:
            raise ValueError(f"Duplicate workflow order: {key}")
        identifiers.add(feature.feature_id)
        order_keys.add(key)
    clothing = [feature.stage for feature in sorted(rows, key=lambda row: row.order) if feature.domain == "CLOTHING"]
    indexes = [CLOTHING_STAGE_ORDER.index(stage) for stage in clothing]
    if indexes != sorted(indexes):
        raise ValueError("Clothing workflow features are not ordered from P0 through P5")
    return rows


def features_for_domain(domain: str) -> tuple[WorkflowFeature, ...]:
    validate_catalog()
    if domain not in DOMAIN_ORDER:
        raise ValueError(f"Unknown workflow domain: {domain}")
    return tuple(sorted((row for row in FEATURES if row.domain == domain), key=lambda row: row.order))


def catalog_document() -> dict:
    rows = validate_catalog()
    return {
        "schema": CATALOG_SCHEMA,
        "version": "V001",
        "domains": list(DOMAIN_ORDER),
        "clothingStageOrder": list(CLOTHING_STAGE_ORDER),
        "features": [
            {
                "id": data.pop("feature_id"),
                **data,
            }
            for data in (asdict(row) for row in rows)
        ],
    }
