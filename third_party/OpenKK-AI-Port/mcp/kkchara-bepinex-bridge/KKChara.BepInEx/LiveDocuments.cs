namespace KKChara.BepInEx
{
    [System.Serializable]
    public sealed class LiveCommandDocument
    {
        public string schema = string.Empty;
        public string commandId = string.Empty;
        public bool allowExtended = false;
        public bool applyFace = false;
        public float[] face = new float[0];
        public bool applyBody = false;
        public float[] body = new float[0];
        public bool applyBodySettings = false;
        public int typeBone = 0;
        public float bustSoftness = 0f;
        public float bustWeight = 0f;
        public bool applyAbmx = false;
        public LiveAbmxModifierDocument[] abmx = new LiveAbmxModifierDocument[0];
        public int abmxCount = 0;
        public string[] abmxBones = new string[0];
        public float[] abmxScales = new float[0];
        public float[] abmxLengths = new float[0];
        public float[] abmxPositions = new float[0];
        public float[] abmxRotations = new float[0];
        public bool applyAccessory = false;
        public int accessorySlot = 0;
        public int expectedAccessoryType = -1;
        public int expectedAccessoryId = -1;
        public string expectedAccessoryParentKey = string.Empty;
        public int accessoryCorrectionMask = 3;
        public float[] accessoryPosition = new float[0];
        public float[] accessoryRotationQuaternion = new float[0];
        public float[] accessoryScale = new float[0];
    }

    [System.Serializable]
    public sealed class LiveVector3Document
    {
        public float x;
        public float y;
        public float z;
    }

    [System.Serializable]
    public sealed class LiveAbmxModifierDocument
    {
        public string bone = string.Empty;
        public LiveVector3Document scale = new LiveVector3Document { x = 1f, y = 1f, z = 1f };
        public float length = 1f;
        public LiveVector3Document position = new LiveVector3Document();
        public LiveVector3Document rotation = new LiveVector3Document();
    }

    [System.Serializable]
    public sealed class LiveRendererContractDocument
    {
        public string rendererName;
        public string rendererPath;
        public string meshName;
        public int vertexCount;
        public int triangleCount;
        public int boneCount;
        public string contractKey;
    }

    [System.Serializable]
    public sealed class LiveStateDocument
    {
        public string schema;
        public string bridgeVersion;
        public string workflowCatalogSchema;
        public string[] workflowDomains;
        public string[] clothingStageOrder;
        public string[] workflowFeatureIds;
        public long sequence;
        public string publishedAtUtc;
        public string character;
        public float[] face;
        public float[] body;
        public float bustSoftness;
        public float bustWeight;
        public int typeBone;
        public int headId;
        public string uncensorBodyGuid;
        public string[] faceNames;
        public string[] bodyNames;
        public LiveRendererContractDocument bodyRenderer;
        public LiveRendererContractDocument faceRenderer;
        public string bodyRendererName;
        public string bodyRendererPath;
        public string bodyMeshName;
        public int bodyVertexCount;
        public int bodyTriangleCount;
        public int bodyBoneCount;
        public string bodyContractKey;
        public string faceRendererName;
        public string faceRendererPath;
        public string faceMeshName;
        public int faceVertexCount;
        public int faceTriangleCount;
        public int faceBoneCount;
        public string faceContractKey;
        public string lastCommandId;
        public string lastError;
        public bool abmxAvailable;
        public LiveAbmxModifierDocument[] abmx;
        public int abmxCount;
        public string[] abmxBones;
        public float[] abmxScales;
        public float[] abmxLengths;
        public float[] abmxPositions;
        public float[] abmxRotations;
        public bool accessoryAvailable;
        public int accessorySlot;
        public int accessoryType;
        public int accessoryId;
        public string accessoryParentKey;
        public float[] accessoryPositions;
        public float[] accessoryRotations;
        public float[] accessoryRotationQuaternions;
        public float[] accessoryScales;
    }
}
