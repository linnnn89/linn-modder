namespace KKChara.BepInEx
{
    [System.Serializable]
    internal sealed class AbmxSamplingPlanDocument
    {
        public string schema = string.Empty;
        public string rendererName = "o_body_a";
        public int settleFrames = 4;
        public string[] parameterNames = new string[0];
        public int[] parameterStarts = new int[0];
        public int[] parameterCounts = new int[0];
        public string[] bones = new string[0];
        public float[] scaleDeltaX = new float[0];
        public float[] scaleDeltaY = new float[0];
        public float[] scaleDeltaZ = new float[0];
        public float[] lengthDelta = new float[0];
        public float[] positionDeltaX = new float[0];
        public float[] positionDeltaY = new float[0];
        public float[] positionDeltaZ = new float[0];
        public float[] rotationDeltaX = new float[0];
        public float[] rotationDeltaY = new float[0];
        public float[] rotationDeltaZ = new float[0];
    }
}
