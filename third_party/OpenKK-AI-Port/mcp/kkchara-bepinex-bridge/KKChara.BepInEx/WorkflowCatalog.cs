namespace KKChara.BepInEx
{
    internal static class WorkflowCatalog
    {
        public const string Schema = "kkchara.live-workflow-catalog.v1";

        public static readonly string[] Domains =
        {
            "HEAD",
            "CLOTHING",
            "RENDERING",
        };

        public static readonly string[] ClothingStageOrder =
        {
            "P0",
            "P1",
            "P2",
            "P3",
            "P4.1",
            "P4.2",
            "P5",
        };

        public static readonly string[] FeatureIds =
        {
            "head.capture-runtime",
            "head.import-runtime",
            "head.fit-residual",
            "head.prepare-materials",
            "clothes.p0-capture-authority",
            "clothes.p1-fit",
            "clothes.p2-rig-contract",
            "clothes.p3-transfer-weights",
            "clothes.p3-mmd-gate",
            "clothes.p41-export-contract",
            "clothes.p42-runtime-contract",
            "clothes.p5-dynamics-contract",
            "rendering.mmd-validate",
            "rendering.mmd-run",
            "rendering.material-restore",
            "maker.camera-control",
            "maker.background-capture",
            "maker.native-card-io",
        };
    }
}
