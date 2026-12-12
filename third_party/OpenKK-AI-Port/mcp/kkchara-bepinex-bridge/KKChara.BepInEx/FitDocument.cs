using System;

namespace KKChara.BepInEx
{
#pragma warning disable 0649 // JsonUtility assigns these fields through reflection.
    [Serializable]
    public sealed class FitDocument
    {
        public string schema;
        public float[] face;
        public float[] body;
    }

    [Serializable]
    public sealed class CaptureDocument
    {
        public string schema = "kkchara.runtime-capture.v2";
        public string bridgeVersion;
        public string character;
        public string capturedAtUtc;
        public float[] face;
        public float[] body;
        public string rendererManifest;
        public string boneManifest;
        public string faceSkinningManifest;
        public string bodySkinningManifest;
        public string bodyNativeSnapshotManifest;
        public string runtimeStructureManifest;
        public string runtimeStructureSchema;
        public bool runtimeStructureStrictReplayable;
        public string poseMode;
        public int canonicalPoseJointCount;
        public int bindPoseJointCount;
        public int poseCorrectionCount;
    }
#pragma warning restore 0649

    [Serializable]
    public sealed class RendererDocument
    {
        public string name;
        public string path;
        public string category;
        public int vertices;
        public int triangles;
        public int uvs;
        public int subMeshes;
        public string meshFile;
        public string[] materials;
        public string[] shaders;
        public string[] mainTextureNames;
        public string[] mainTextureFiles;
        public float[] mainTextureScale;
        public float[] mainTextureOffset;
    }

    public sealed class BoneDocument
    {
        public string name;
        public string path;
        public string parent;
        public float[] position;
    }

    public sealed class SkinningDocument
    {
        public string rendererName;
        public string rendererPath;
        public float[] localVertices;
        public float[] runtimeVertices;
        public float[] localJacobians;
        public SkinningBoneDocument[] bones;
        public SkinningWeightDocument[] weights;
    }

    public sealed class SkinningBoneDocument
    {
        public string name;
        public string path;
        public float[] rootMatrix;
    }

    public sealed class SkinningWeightDocument
    {
        public float[] weights;
        public int[] boneIndices;
    }

    [Serializable]
    public sealed class NativeBodySnapshotDocument
    {
        public string schema = "kkchara.native-body-snapshot.v1";
        public string character;
        public string capturedAtUtc;
        public string poseMode;
        public string coordinateSpace;
        public string rendererName;
        public string rendererPath;
        public string rootBoneName;
        public string rootBonePath;
        public string skeletonRootName;
        public string skeletonRootPath;
        public string hierarchyRootPath;
        public string hierarchyRootParentPath;
        public string hierarchyPolicy;
        public int vertexCount;
        public int subMeshCount;
        public int skinBoneCount;
        public int bindPoseCount;
        public int hierarchyBoneCount;
        public int blendShapeCount;
        public float[] rendererToCharacterMatrix;
        public float[] rendererLocalToWorldMatrix;
        public float[] characterWorldToLocalMatrix;
        public float[] boundsCenter;
        public float[] boundsExtents;
        public string[] materials;
        public NativeBodyDataFileDocument[] dataFiles;
        public NativeBodySubMeshDocument[] subMeshes;
        public NativeBodyBoneDocument[] bones;
        public NativeBodyBlendShapeDocument[] blendShapes;
    }

    [Serializable]
    public sealed class NativeBodyDataFileDocument
    {
        public string role;
        public string file;
        public string elementType;
        public int components;
        public int count;
        public long bytes;
        public string sha256;
    }

    [Serializable]
    public sealed class NativeBodySubMeshDocument
    {
        public int index;
        public int materialIndex;
        public int triangleCount;
        public string triangleRole;
    }

    [Serializable]
    public sealed class NativeBodyBoneDocument
    {
        public string name;
        public string path;
        public string parentPath;
        public int skinIndex;
        public string transformAuthority;
        public float[] localPosition;
        public float[] localRotation;
        public float[] localScale;
        public float[] localMatrix;
        public float[] currentRootMatrix;
        public float[] worldMatrix;
        public float[] bindPose;
        public float[] bindRootMatrix;
    }

    [Serializable]
    public sealed class NativeBodyBlendShapeDocument
    {
        public int index;
        public string name;
        public NativeBodyBlendShapeFrameDocument[] frames;
    }

    [Serializable]
    public sealed class NativeBodyBlendShapeFrameDocument
    {
        public int index;
        public float weight;
        public string deltaPositionRole;
        public string deltaNormalRole;
        public string deltaTangentRole;
    }
}
