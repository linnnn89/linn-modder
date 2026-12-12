using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text;
using BepInEx;
using HarmonyLib;
using KKABMX.Core;
using KKAPI.Maker;
using KK_Plugins.MaterialEditor;
using MaterialEditorAPI;
using UnityEngine;
using ObjectType = KK_Plugins.MaterialEditor.MaterialEditorCharaController.ObjectType;
using RendererProperties = MaterialEditorAPI.MaterialAPI.RendererProperties;
using ShaderPropertyData = MaterialEditorAPI.MaterialEditorPluginBase.ShaderPropertyData;
using ShaderPropertyType = MaterialEditorAPI.MaterialAPI.ShaderPropertyType;
using Object = UnityEngine.Object;

namespace KKMEWearableController;

[BepInPlugin("local.kkchara.me.wearablecontroller.v001", "KK ME Character Material Controller", "0.8.4")]
[BepInDependency("com.deathweasel.bepinex.materialeditor", "3.5.0.2")]
[BepInDependency("KKABMX.Core", "4.4.6.3")]
public sealed partial class Plugin : BaseUnityPlugin
{
	private static class ResponseJson
	{
		public static string Serialize(object value)
		{
			StringBuilder stringBuilder = new StringBuilder(4096);
			WriteValue(stringBuilder, value, 0);
			stringBuilder.Append('\n');
			return stringBuilder.ToString();
		}

		public static void AssertContract()
		{
			RuntimeResponse runtimeResponse = new RuntimeResponse();
			runtimeResponse.schema = "probe";
			runtimeResponse.bridgeVersion = Version;
			runtimeResponse.characters = new CharacterState[1]
			{
				new CharacterState
				{
					characterId = "probe-character",
					objects = new WearableState[1]
					{
						new WearableState
						{
							objectId = "probe-character-object",
							objectType = "Character"
						}
					},
					wearables = new WearableState[1]
					{
						new WearableState
						{
							objectId = "probe-wearable"
						}
					}
				}
			};
			string text = Serialize(runtimeResponse);
			if (text.IndexOf("\"characters\":[{", StringComparison.Ordinal) < 0 || text.IndexOf("\"objects\":[{", StringComparison.Ordinal) < 0 || text.IndexOf("probe-character-object", StringComparison.Ordinal) < 0 || text.IndexOf("\"wearables\":[{", StringComparison.Ordinal) < 0 || text.IndexOf("probe-wearable", StringComparison.Ordinal) < 0)
			{
				throw new InvalidOperationException("Deep response JSON self-test failed.");
			}
		}

		private static void WriteValue(StringBuilder builder, object value, int depth)
		{
			if (depth > 32)
			{
				throw new InvalidOperationException("Response JSON depth exceeds 32.");
			}
			if (value == null)
			{
				builder.Append("null");
				return;
			}
			Type type = value.GetType();
			if (value is string || value is char)
			{
				WriteString(builder, Convert.ToString(value, CultureInfo.InvariantCulture));
				return;
			}
			if (value is bool)
			{
				builder.Append(((bool)value) ? "true" : "false");
				return;
			}
			if (type.IsEnum)
			{
				WriteString(builder, value.ToString());
				return;
			}
			TypeCode typeCode = Type.GetTypeCode(type);
			if (typeCode >= TypeCode.SByte && typeCode <= TypeCode.Decimal)
			{
				if (value is float && (float.IsNaN((float)value) || float.IsInfinity((float)value)))
				{
					throw new InvalidOperationException("Response contains a non-finite float.");
				}
				if (value is double && (double.IsNaN((double)value) || double.IsInfinity((double)value)))
				{
					throw new InvalidOperationException("Response contains a non-finite double.");
				}
				builder.Append(Convert.ToString(value, CultureInfo.InvariantCulture));
				return;
			}
			if (value is DateTime)
			{
				WriteString(builder, ((DateTime)value).ToString("o", CultureInfo.InvariantCulture));
				return;
			}
			if (value is IEnumerable enumerable)
			{
				builder.Append('[');
				bool flag = true;
				foreach (object item in enumerable)
				{
					if (!flag)
					{
						builder.Append(',');
					}
					WriteValue(builder, item, depth + 1);
					flag = false;
				}
				builder.Append(']');
				return;
			}
			FieldInfo[] array = (from field in type.GetFields(BindingFlags.Instance | BindingFlags.Public)
				where !field.IsNotSerialized
				orderby field.MetadataToken
				select field).ToArray();
			if (array.Length == 0)
			{
				throw new InvalidOperationException("Unsupported response JSON type without public fields: " + type.FullName);
			}
			builder.Append('{');
			for (int num = 0; num < array.Length; num++)
			{
				if (num != 0)
				{
					builder.Append(',');
				}
				WriteString(builder, array[num].Name);
				builder.Append(':');
				WriteValue(builder, array[num].GetValue(value), depth + 1);
			}
			builder.Append('}');
		}

		private static void WriteString(StringBuilder builder, string value)
		{
			builder.Append('"');
			string text = value ?? string.Empty;
			foreach (char c in text)
			{
				switch (c)
				{
				case '"':
					builder.Append("\\\"");
					continue;
				case '\\':
					builder.Append("\\\\");
					continue;
				case '\b':
					builder.Append("\\b");
					continue;
				case '\f':
					builder.Append("\\f");
					continue;
				case '\n':
					builder.Append("\\n");
					continue;
				case '\r':
					builder.Append("\\r");
					continue;
				case '\t':
					builder.Append("\\t");
					continue;
				}
				if (c < ' ')
				{
					StringBuilder stringBuilder = builder.Append("\\u");
					int num = c;
					stringBuilder.Append(num.ToString("x4", CultureInfo.InvariantCulture));
				}
				else
				{
					builder.Append(c);
				}
			}
			builder.Append('"');
		}
	}

	private sealed class RuntimeModel
	{
		public string InventoryId;

		public string DiscoveryRoute;

		public readonly List<CharacterTarget> Characters = new List<CharacterTarget>();

		public readonly List<WearableTarget> Wearables = new List<WearableTarget>();

		public readonly List<RendererTarget> Renderers = new List<RendererTarget>();

		public readonly List<MaterialTarget> Materials = new List<MaterialTarget>();
	}

	private sealed class CharacterTarget
	{
		public string Id;

		public ChaControl Character;

		public MaterialEditorCharaController Controller;

		public readonly List<WearableTarget> Wearables = new List<WearableTarget>();
	}

	private sealed class WearableTarget
	{
		public string Id;

		public CharacterTarget Character;

		public string ObjectTypeName;

		public ObjectType ObjectType;

		public int Slot;

		public string SlotLabel;

		public GameObject Root;

		public readonly List<RendererTarget> Renderers = new List<RendererTarget>();

		public readonly List<MaterialTarget> Materials = new List<MaterialTarget>();
	}

	private sealed class RendererTarget
	{
		public string Id;

		public WearableTarget Wearable;

		public Renderer Renderer;

		public string Path;

		public string Region;

		public readonly List<BindingTarget> Bindings = new List<BindingTarget>();
	}

	private sealed class MaterialTarget
	{
		public string Id;

		public WearableTarget Wearable;

		public string Name;

		public string Role;

		public Material Primary;

		public readonly List<BindingTarget> Bindings = new List<BindingTarget>();
	}

	private sealed class BindingTarget
	{
		public RendererTarget RendererTarget;

		public Material Material;

		public int MaterialSlot;
	}

	private sealed class Transaction
	{
		public string Id;

		public string InventoryId;

		public string Action;

		public string CreatedUtc;

		public readonly List<UndoEntry> Undo = new List<UndoEntry>();
	}

	private sealed class UndoEntry
	{
		public string Kind;

		public WearableTarget Wearable;

		public Material Material;

		public string MaterialName;

		public string PropertyName;

		public Renderer Renderer;

		public RendererProperties RendererProperty;

		public ChaControl Character;

		public bool RestoreSkinMainColor;

		public bool RestoreSkinSubColor;

		public bool RestoreSkinGlossPower;

		public Color PreviousSkinMainColor;

		public Color PreviousSkinSubColor;

		public float PreviousSkinGlossPower;

		public MakerNativeAnatomyState PreviousNativeAnatomy;

		public string[] NativeAnatomyTouchedAbmxBones = new string[0];

		public bool HadOverride;

		public float PreviousFloat;

		public int PreviousInt;

		public bool PreviousBool;

		public Color PreviousColor;

		public Vector2 PreviousVector;

		public string PreviousString;

		public Texture PreviousTexture;

		public byte[] PreviousBytes;

		public readonly List<MaterialSnapshotBinding> MaterialSnapshots = new List<MaterialSnapshotBinding>();
	}

	private sealed class MaterialSnapshotBinding
	{
		public Material Live;

		public Material Snapshot;
	}

	[Serializable]
	public sealed class RuntimeCommand
	{
		public string schema;

		public string commandId;

		public string action;

		public string plannedAction;

		public string expectedInventoryId;

		public string expectedSelectionDigest;

		public int expectedTargetCount;

		public string characterId;

		public string objectType;

		public int slot = -1;

		public string objectId;

		public string materialId;

		public string rendererId;

		public string materialNamePattern;

		public string materialRolePattern;

		public string shaderNamePattern;

		public string rendererNamePattern;

		public string regionPattern;

		public string propertyName;

		public string propertyType;

		public float floatValue;

		public bool boolValue;

		public int intValue;

		public float colorR;

		public float colorG;

		public float colorB;

		public float colorA = 1f;

		public float vectorX;

		public float vectorY;

		public string stringValue;

		public string texturePath;

		public string textureSha256;

		public string textureColorSpace;

		public bool allowPartialBindings;

		public bool allowCrossRegionBindings;

		public bool includeInventory;

		public bool captureScreenshot;

		public string screenshotName;

		public string transactionId;

		public string expectedMakerBodyRenderDigest;

		public string expectedNativeAnatomyDigest;

		public MakerNativeAnatomyState nativeAnatomy;

		public bool setSkinMainColor;

		public float skinMainR;

		public float skinMainG;

		public float skinMainB;

		public float skinMainA = 1f;

		public bool setSkinSubColor;

		public float skinSubR;

		public float skinSubG;

		public float skinSubB;

		public float skinSubA = 1f;

		public bool setSkinGlossPower;

		public float skinGlossPower;

		public string presetName;

		public string presetSha256;
	}

	[Serializable]
	public sealed class RuntimeResponse
	{
		public string schema;

		public string commandId;

		public string action;

		public string bridgeVersion;

		public string capturedAtUtc;

		public bool success;

		public string error;

		public string inventoryId;

		public string discoveryRoute;

		public int discoveredCharacterCount;

		public string persistenceBoundary;

		public string screenshotPath;

		public string screenshotSha256;

		public CharacterState[] characters = new CharacterState[0];

		public SelectionState selection;

		public MutationState mutation;

		public TextureExportState textureExport;

		public HistoryState[] history = new HistoryState[0];

		public MakerBodyRenderState makerBodyRender;

		public string makerBodyRenderPresetPath;

		public string makerBodyRenderPresetSha256;

		public MakerNativeAnatomyState makerNativeAnatomy;

		public string makerNativeAnatomyPresetPath;

		public string makerNativeAnatomyPresetSha256;
	}

	[Serializable]
	public sealed class CharacterState
	{
		public string characterId;

		public string name;

		public int instanceId;

		public int coordinateIndex;

		public WearableState[] objects = new WearableState[0];

		public WearableState[] wearables = new WearableState[0];

		public MakerBodyRenderState makerBodyRender;

		public MakerNativeAnatomyState makerNativeAnatomy;
	}

	[Serializable]
	public sealed class MakerBodyRenderState
	{
		public string characterId;

		public float[] skinMainColor = new float[0];

		public float[] skinSubColor = new float[0];

		public float skinGlossPower;

		public string stateDigest;

		public string domain = "MakerBuiltInBodyRendering";
	}

	[Serializable]
	public sealed class MakerBodyRenderPreset
	{
		public string schema;

		public string name;

		public float[] skinMainColor = new float[0];

		public float[] skinSubColor = new float[0];

		public float skinGlossPower;
	}

	[Serializable]
	public sealed class MakerNativeBodyState
	{
		public string[] shapeValueBodyNames = new string[0];

		public float[] shapeValueBody = new float[0];

		public float bustSoftness;

		public float bustWeight;

		public int typeBone;

		public int skinId;

		public int detailId;

		public float detailPower;

		public float[] skinMainColor = new float[0];

		public float[] skinSubColor = new float[0];

		public float skinGlossPower;

		public int[] paintId = new int[0];

		public float[] paintColor = new float[0];

		public int[] paintLayoutId = new int[0];

		public float[] paintLayout = new float[0];

		public int sunburnId;

		public float[] sunburnColor = new float[0];

		public int nipId;

		public float[] nipColor = new float[0];

		public float nipGlossPower;

		public float areolaSize;

		public int underhairId;

		public float[] underhairColor = new float[0];

		public float[] nailColor = new float[0];

		public float nailGlossPower;

		public bool drawAddLine;
	}

	[Serializable]
	public sealed class AbmxBoneState
	{
		public string boneName;

		public float[] scale = new float[0];

		public float length = 1f;

		public float[] position = new float[0];

		public float[] rotation = new float[0];

		public bool coordinateSpecific;
	}

	[Serializable]
	public sealed class MakerNativeAnatomyState
	{
		public string characterId;

		public MakerNativeBodyState nativeBody;

		public AbmxBoneState[] abmxResidual = new AbmxBoneState[0];

		public int excludedCoordinateSpecificAbmxCount;

		public string stateDigest;

		public string domain = "MakerNativeBodyAndABMXResidual";

		public string persistenceBoundary = "Native values persist only when the user saves the card; ABMX residuals persist through the installed ABMX extended-data handler when the user saves the card.";
	}

	[Serializable]
	public sealed class MakerNativeAnatomyPreset
	{
		public string schema;

		public string name;

		public MakerNativeBodyState nativeBody;

		public AbmxBoneState[] abmxResidual = new AbmxBoneState[0];
	}

	[Serializable]
	public sealed class LegacyMakerBodyPreset
	{
		public string schema;

		public string name;

		public string[] bodySliderNames = new string[0];

		public float[] body = new float[0];
	}

	[Serializable]
	public sealed class WearableState
	{
		public string objectId;

		public string objectType;

		public int slot;

		public string slotLabel;

		public int coordinateIndex;

		public string rootName;

		public string rootPath;

		public bool active;

		public RendererState[] renderers = new RendererState[0];

		public MaterialState[] materials = new MaterialState[0];
	}

	[Serializable]
	public sealed class RendererState
	{
		public string rendererId;

		public string name;

		public string path;

		public string region;

		public string rendererType;

		public bool enabled;

		public bool gameObjectActiveSelf;

		public bool activeInHierarchy;

		public int shadowCastingMode;

		public bool receiveShadows;

		public bool updateWhenOffscreen;

		public int meshVertices;

		public int meshSubmeshes;

		public BindingState[] bindings = new BindingState[0];

		public RendererPropertyState[] properties = new RendererPropertyState[0];
	}

	[Serializable]
	public sealed class BindingState
	{
		public int materialSlot;

		public string materialName;

		public string shader;

		public int renderQueue;
	}

	[Serializable]
	public sealed class RendererPropertyState
	{
		public string name;

		public string current;

		public string meOverride;

		public string original;

		public bool overridePresent;
	}

	[Serializable]
	public sealed class MaterialState
	{
		public string materialId;

		public string name;

		public string role;

		public string primaryRendererId;

		public string primaryRendererPath;

		public int activeBindingCount;

		public int enabledBindingCount;

		public string[] regions = new string[0];

		public string shader;

		public string shaderMeOverride;

		public string shaderOriginal;

		public bool shaderOverridePresent;

		public int renderQueue;

		public string renderQueueMeOverride;

		public string renderQueueOriginal;

		public bool renderQueueOverridePresent;

		public bool heterogeneousBindings;

		public MaterialBindingState[] bindings = new MaterialBindingState[0];

		public PropertyState[] properties = new PropertyState[0];

		public OrphanOverrideState[] orphanOverrides = new OrphanOverrideState[0];
	}

	[Serializable]
	public sealed class MaterialBindingState
	{
		public string rendererId;

		public string rendererPath;

		public string region;

		public bool rendererEnabled;

		public bool activeInHierarchy;

		public int materialSlot;

		public string shader;
	}

	[Serializable]
	public sealed class PropertyState
	{
		public string name;

		public string type;

		public bool manifestVisible;

		public string current;

		public string meOverride;

		public string original;

		public bool overridePresent;

		public bool hasMin;

		public float min;

		public bool hasMax;

		public float max;

		public int supportedBindings;

		public int totalBindings;

		public bool uniformAcrossBindings;

		public string textureName;

		public int textureWidth;

		public int textureHeight;

		public string textureType;

		public bool textureOverridePresent;

		public string textureOverrideSha256;

		public string offset;

		public string offsetMeOverride;

		public string offsetOriginal;

		public string scale;

		public string scaleMeOverride;

		public string scaleOriginal;
	}

	[Serializable]
	public sealed class OrphanOverrideState
	{
		public string type;

		public string name;

		public string value;

		public string original;

		public string reason;
	}

	[Serializable]
	public sealed class SelectionState
	{
		public string plannedAction;

		public string targetDomain;

		public int targetCount;

		public string[] targetIds = new string[0];

		public string requestedRegionPattern;

		public string requestedMaterialRolePattern;

		public string[] crossRegionTargetIds = new string[0];

		public string selectionDigest;
	}

	[Serializable]
	public sealed class MutationState
	{
		public string transactionId;

		public string action;

		public int targetCount;

		public string status;

		public bool canPersistOnlyIfUserSaves;

		public string domain;

		public string[] changedFields = new string[0];

		public MakerBodyRenderState beforeMakerBodyRender;

		public MakerBodyRenderState afterMakerBodyRender;

		public MakerNativeAnatomyState beforeMakerNativeAnatomy;

		public MakerNativeAnatomyState afterMakerNativeAnatomy;
	}

	[Serializable]
	public sealed class HistoryState
	{
		public string transactionId;

		public string inventoryId;

		public string action;

		public int targetCount;

		public string createdUtc;

		public bool isLatest;
	}

	public const string Guid = "local.kkchara.me.wearablecontroller.v001";

	public const string Name = "KK ME Character Material Controller";

	public const string Version = "0.8.4";

	private const string CommandSchema = "kkme.wearable-controller.command.v1";

	private const string ResponseSchema = "kkme.wearable-controller.response.v1";

	private const int MaxBatchTargets = 256;

	private const int MaxTextureBytes = 67108864;

	private static readonly string[] MutatingActions = new string[10] { "set-float", "set-color", "set-keyword", "set-texture", "set-texture-offset", "set-texture-scale", "set-shader", "set-render-queue", "set-renderer", "reset-property" };

	private static readonly string[] PlannedActions = MutatingActions.Concat(new string[2] { "reset-renderer", "export-texture" }).ToArray();

	private static readonly string[] MakerBodyActions = new string[4] { "maker-body-render-get", "maker-body-render-set", "maker-body-render-load-preset", "maker-body-render-save-preset" };

	private static readonly string[] MakerBodyMutatingActions = new string[2] { "maker-body-render-set", "maker-body-render-load-preset" };

	private static readonly string[] MakerNativeAnatomyActions = new string[5] { "maker-anatomy-get", "maker-anatomy-set", "maker-anatomy-load-preset", "maker-anatomy-save-preset", "maker-anatomy-load-legacy-body-preset" };

	private static readonly string[] MakerNativeAnatomyMutatingActions = new string[3] { "maker-anatomy-set", "maker-anatomy-load-preset", "maker-anatomy-load-legacy-body-preset" };

	private static readonly string[] NativeBodyShapeNames = new string[44]
	{
		"height", "head_size", "neck_width", "neck_depth", "bust_size", "bust_height", "bust_spread", "bust_horizontal", "bust_angle", "bust_pointiness", "bust_shape", "areola_bulge", "nipple_width", "nipple_erection", "torso_shoulder_width", "torso_shoulder_depth", "upper_torso_width", "upper_torso_depth", "lower_torso_width", "lower_torso_depth", "waist_height", "belly", "upper_waist_width", "upper_waist_depth", "lower_waist_width", "lower_waist_depth", "hip_size", "hip_angle", "upper_thigh_width", "upper_thigh_depth", "lower_thigh_width", "lower_thigh_depth", "below_knee_width", "below_knee_depth", "calf", "ankle_width", "ankle_depth", "shoulder_width", "shoulder_depth", "upper_arm_width", "upper_arm_depth", "elbow_width", "elbow_depth", "forearm"
	};

	private static readonly string[] SupportedObjectTypes = new string[4] { "Character", "Clothing", "Accessory", "Hair" };

	private static readonly string[] CharacterRegions = new string[3] { "body", "head", "character-other" };

	private static readonly string[] ClothingLabels = new string[8] { "top", "bottom", "bra", "shorts", "gloves", "pantyhose", "socks", "shoes" };

	private string _root;

	private string _commandPath;

	private string _responseRoot;

	private string _screenshotRoot;

	private string _textureStagingRoot;

	private string _bodyRenderPresetRoot;

	private string _nativeAnatomyPresetRoot;

	private string _legacyBodyPresetRoot;

	private Harmony _harmony;

	private bool _busy;

	private float _nextPoll;

	private readonly List<Transaction> _history = new List<Transaction>();

	private string _historyInventoryId = string.Empty;

	private void Awake()
	{
		ResponseJson.AssertContract();
		_harmony = new Harmony(Guid);
		_harmony.PatchAll(typeof(Plugin).Assembly);
		_root = Path.Combine(Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara"), "me-wearable-controller-v001");
		_commandPath = Path.Combine(_root, "command.json");
		_responseRoot = Path.Combine(_root, "responses");
		_screenshotRoot = Path.Combine(_root, "screenshots");
		_textureStagingRoot = Path.Combine(_root, "texture_staging");
		_bodyRenderPresetRoot = Path.Combine(Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara"), "body-render-presets");
		_nativeAnatomyPresetRoot = Path.Combine(Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara"), "native-anatomy-presets");
		_legacyBodyPresetRoot = Path.Combine(Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara"), "body-presets");
		Directory.CreateDirectory(_root);
		Directory.CreateDirectory(_responseRoot);
		Directory.CreateDirectory(_screenshotRoot);
		Directory.CreateDirectory(_textureStagingRoot);
		Directory.CreateDirectory(_bodyRenderPresetRoot);
		Directory.CreateDirectory(_nativeAnatomyPresetRoot);
		Directory.CreateDirectory(_legacyBodyPresetRoot);
		Logger.LogInfo((object)("KK ME Character Material Controller v" + Version + " loaded. ME control and guarded runtime PNG texture export/import, baseline-preserving native Maker body state, bounded ABMX body residual control, and nested anatomy JSON hydration are enabled; no card is saved automatically."));
	}

	private void OnDestroy()
	{
		DisposeHistory();
		if (_harmony != null)
		{
			_harmony.UnpatchSelf();
			_harmony = null;
		}
	}

	[HarmonyPatch(typeof(MaterialAPI), "GetRendererList")]
	private static class CompleteCharacterRendererDiscoveryPatch
	{
		[HarmonyPostfix]
		private static void Postfix(GameObject gameObject, ref IEnumerable<Renderer> __result)
		{
			if ((Object)(object)gameObject == (Object)null)
			{
				return;
			}
			ChaControl componentInParent = gameObject.GetComponentInParent<ChaControl>();
			if ((Object)(object)componentInParent == (Object)null || !IsMaterialEditorCharacterObjectRoot(componentInParent, gameObject))
			{
				return;
			}
			IEnumerable<Renderer> enumerable = ((Object)(object)((Component)componentInParent).gameObject == (Object)(object)gameObject) ? GetCharacterOwnedRenderers(componentInParent) : GetCompleteRenderers(gameObject);
			__result = (__result ?? Enumerable.Empty<Renderer>()).Concat(enumerable).Where((Renderer renderer) => (Object)(object)renderer != (Object)null).GroupBy((Renderer renderer) => ((Object)renderer).GetInstanceID()).Select((IGrouping<int, Renderer> group) => group.First()).ToArray();
		}
	}

	private void Update()
	{
		if (!_busy && !(Time.realtimeSinceStartup < _nextPoll))
		{
			_nextPoll = Time.realtimeSinceStartup + 0.2f;
			if (File.Exists(_commandPath))
			{
				_busy = true;
				((MonoBehaviour)this).StartCoroutine(ProcessCommand());
			}
		}
	}

	private IEnumerator ProcessCommand()
	{
		RuntimeResponse response = new RuntimeResponse
		{
			schema = "kkme.wearable-controller.response.v1",
			bridgeVersion = Version,
			success = false,
			capturedAtUtc = DateTime.UtcNow.ToString("O"),
		persistenceBoundary = "ME overrides, native Maker body values, and ABMX residuals are changed in memory. They persist only if the user later saves a card or coordinate. Local preset files are separate artifacts and never save a card."
		};
		string responsePath = null;
		string screenshotPath = null;
		try
		{
			string text = File.ReadAllText(_commandPath);
			File.Delete(_commandPath);
			RuntimeCommand runtimeCommand = JsonUtility.FromJson<RuntimeCommand>(text);
			HydrateNativeAnatomyCommand(runtimeCommand, text);
			ValidateCommand(runtimeCommand);
			response.commandId = runtimeCommand.commandId;
			response.action = runtimeCommand.action;
			responsePath = Path.Combine(_responseRoot, runtimeCommand.commandId + ".json");
			if (File.Exists(responsePath))
			{
				throw new InvalidOperationException("Response already exists for commandId: " + runtimeCommand.commandId);
			}
			RuntimeModel runtimeModel = BuildRuntimeModel();
			response.inventoryId = runtimeModel.InventoryId;
			response.discoveryRoute = runtimeModel.DiscoveryRoute;
			response.discoveredCharacterCount = runtimeModel.Characters.Count;
			ClearHistoryIfInventoryChanged(runtimeModel.InventoryId);
			if (runtimeCommand.action == "inventory" || runtimeCommand.action == "capture")
			{
				response.characters = CaptureCharacters(runtimeModel);
			}
			else if (runtimeCommand.action == "resolve")
			{
				response.selection = ResolveSelection(runtimeModel, runtimeCommand, runtimeCommand.plannedAction);
			}
			else if (runtimeCommand.action == "export-texture")
			{
				RequireInventory(runtimeCommand, runtimeModel);
				response.selection = ResolveSelection(runtimeModel, runtimeCommand, runtimeCommand.action);
				ValidateSelectionCommit(runtimeCommand, response.selection);
				response.textureExport = ExportTexture(runtimeModel, runtimeCommand, response.selection);
			}
			else if (runtimeCommand.action == "history")
			{
				response.history = CaptureHistory();
			}
			else if (runtimeCommand.action == "maker-body-render-get")
			{
				CharacterTarget characterTarget = RequireCharacter(runtimeModel, runtimeCommand.characterId);
				response.makerBodyRender = CaptureMakerBodyRenderState(characterTarget);
			}
			else if (runtimeCommand.action == "maker-body-render-save-preset")
			{
				RequireInventory(runtimeCommand, runtimeModel);
				CharacterTarget characterTarget2 = RequireCharacter(runtimeModel, runtimeCommand.characterId);
				RequireMakerBodyRenderDigest(runtimeCommand, characterTarget2);
				response.makerBodyRender = CaptureMakerBodyRenderState(characterTarget2);
				response.mutation = SaveMakerBodyRenderPreset(runtimeCommand, response.makerBodyRender, out string presetPath, out string presetSha256);
				response.makerBodyRenderPresetPath = presetPath;
				response.makerBodyRenderPresetSha256 = presetSha256;
			}
			else if (MakerBodyMutatingActions.Contains(runtimeCommand.action))
			{
				RequireInventory(runtimeCommand, runtimeModel);
				response.mutation = ApplyMakerBodyRenderMutation(runtimeModel, runtimeCommand, out string loadedPresetPath, out string loadedPresetSha256);
				response.makerBodyRender = response.mutation.afterMakerBodyRender;
				response.makerBodyRenderPresetPath = loadedPresetPath;
				response.makerBodyRenderPresetSha256 = loadedPresetSha256;
			}
			else if (runtimeCommand.action == "maker-anatomy-get")
			{
				CharacterTarget characterTarget3 = RequireCharacter(runtimeModel, runtimeCommand.characterId);
				response.makerNativeAnatomy = CaptureMakerNativeAnatomyState(characterTarget3);
			}
			else if (runtimeCommand.action == "maker-anatomy-save-preset")
			{
				RequireInventory(runtimeCommand, runtimeModel);
				CharacterTarget characterTarget4 = RequireCharacter(runtimeModel, runtimeCommand.characterId);
				RequireNativeAnatomyDigest(runtimeCommand, characterTarget4);
				response.makerNativeAnatomy = CaptureMakerNativeAnatomyState(characterTarget4);
				response.mutation = SaveMakerNativeAnatomyPreset(runtimeCommand, response.makerNativeAnatomy, out string nativePresetPath, out string nativePresetSha256);
				response.makerNativeAnatomyPresetPath = nativePresetPath;
				response.makerNativeAnatomyPresetSha256 = nativePresetSha256;
			}
			else if (MakerNativeAnatomyMutatingActions.Contains(runtimeCommand.action))
			{
				RequireInventory(runtimeCommand, runtimeModel);
				response.mutation = ApplyMakerNativeAnatomyMutation(runtimeModel, runtimeCommand, out string loadedNativePresetPath, out string loadedNativePresetSha256);
				response.makerNativeAnatomy = response.mutation.afterMakerNativeAnatomy;
				response.makerNativeAnatomyPresetPath = loadedNativePresetPath;
				response.makerNativeAnatomyPresetSha256 = loadedNativePresetSha256;
			}
			else if (runtimeCommand.action == "revert-last")
			{
				RequireInventory(runtimeCommand, runtimeModel);
				response.mutation = RevertLast(runtimeCommand, runtimeModel);
				response.characters = (runtimeCommand.includeInventory ? CaptureCharacters(BuildRuntimeModel()) : new CharacterState[0]);
			}
			else
			{
				RequireInventory(runtimeCommand, runtimeModel);
				SelectionState selection = ResolveSelection(runtimeModel, runtimeCommand, runtimeCommand.action);
				ValidateSelectionCommit(runtimeCommand, selection);
				response.selection = selection;
				response.mutation = ApplyMutation(runtimeModel, runtimeCommand, selection);
				response.characters = (runtimeCommand.includeInventory ? CaptureCharacters(BuildRuntimeModel()) : new CharacterState[0]);
			}
			if (runtimeCommand.captureScreenshot || runtimeCommand.action == "capture")
			{
				string text2 = (string.IsNullOrEmpty(runtimeCommand.screenshotName) ? (runtimeCommand.commandId + ".png") : runtimeCommand.screenshotName);
				ValidateFileName(text2);
				if (!text2.EndsWith(".png", StringComparison.OrdinalIgnoreCase))
				{
					text2 += ".png";
				}
				screenshotPath = Path.Combine(_screenshotRoot, text2);
				if (File.Exists(screenshotPath))
				{
					throw new InvalidOperationException("Screenshot already exists: " + screenshotPath);
				}
			}
		}
		catch (Exception ex)
		{
			response.error = ex.GetType().Name + ": " + ex.Message;
			Logger.LogError((object)ex);
		}
		if (string.IsNullOrEmpty(response.error) && !string.IsNullOrEmpty(screenshotPath))
		{
			yield return null;
			yield return (object)new WaitForEndOfFrame();
			try
			{
				Application.CaptureScreenshot(screenshotPath);
			}
			catch (Exception ex2)
			{
				response.error = ex2.GetType().Name + ": " + ex2.Message;
				Logger.LogError((object)ex2);
			}
		}
		if (string.IsNullOrEmpty(response.error) && !string.IsNullOrEmpty(screenshotPath))
		{
			for (int frame = 0; frame < 180; frame++)
			{
				if (File.Exists(screenshotPath))
				{
					break;
				}
				yield return null;
			}
			try
			{
				if (!File.Exists(screenshotPath))
				{
					throw new InvalidOperationException("Screenshot was not written within 180 frames.");
				}
				response.screenshotPath = screenshotPath;
				response.screenshotSha256 = Sha256File(screenshotPath);
			}
			catch (Exception ex3)
			{
				response.error = ex3.GetType().Name + ": " + ex3.Message;
				Logger.LogError((object)ex3);
			}
		}
		response.success = string.IsNullOrEmpty(response.error);
		try
		{
			if (string.IsNullOrEmpty(response.commandId))
			{
				response.commandId = "invalid-" + DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
			}
			if (string.IsNullOrEmpty(responsePath))
			{
				responsePath = Path.Combine(_responseRoot, response.commandId + ".json");
			}
			if (!File.Exists(responsePath))
			{
				File.WriteAllText(responsePath, ResponseJson.Serialize(response), new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
			}
		}
		catch (Exception ex4)
		{
			Logger.LogError((object)("Could not write wearable controller response: " + ex4));
		}
		_busy = false;
	}

	private static void ValidateCommand(RuntimeCommand command)
	{
		if (command == null || command.schema != "kkme.wearable-controller.command.v1")
		{
			throw new InvalidOperationException("Command schema must be kkme.wearable-controller.command.v1.");
		}
		if (string.IsNullOrEmpty(command.commandId))
		{
			throw new InvalidOperationException("commandId is required.");
		}
		ValidateFileName(command.commandId);
		if (!new string[5] { "inventory", "capture", "resolve", "history", "revert-last" }.Contains(command.action) && !MutatingActions.Contains(command.action) && command.action != "reset-renderer" && command.action != "export-texture" && !MakerBodyActions.Contains(command.action) && !MakerNativeAnatomyActions.Contains(command.action))
		{
			throw new InvalidOperationException("Unsupported action: " + command.action);
		}
		if (MakerBodyActions.Contains(command.action))
		{
			ValidateMakerBodyCommand(command);
		}
		if (MakerNativeAnatomyActions.Contains(command.action))
		{
			ValidateMakerNativeAnatomyCommand(command);
		}
		if (command.action == "resolve" && !PlannedActions.Contains(command.plannedAction))
		{
			throw new InvalidOperationException("resolve requires a supported plannedAction.");
		}
		if (!string.IsNullOrEmpty(command.objectType) && !SupportedObjectTypes.Contains(command.objectType))
		{
			throw new InvalidOperationException("objectType must be Character, Clothing, Accessory, Hair, or empty.");
		}
		if (command.slot < -1)
		{
			throw new InvalidOperationException("slot must be -1 or a non-negative index.");
		}
		if (command.expectedTargetCount < 0 || command.expectedTargetCount > 256)
		{
			throw new InvalidOperationException("expectedTargetCount is outside the safe batch limit.");
		}
		if (!string.IsNullOrEmpty(command.screenshotName))
		{
			ValidateFileName(command.screenshotName);
		}
		if (!string.IsNullOrEmpty(command.propertyName) && command.propertyName.StartsWith("_", StringComparison.Ordinal))
		{
			throw new InvalidOperationException("ME property names must not include the leading underscore.");
		}
		ValidatePattern(command.materialNamePattern, "materialNamePattern");
		ValidatePattern(command.shaderNamePattern, "shaderNamePattern");
		ValidatePattern(command.rendererNamePattern, "rendererNamePattern");
		ValidatePattern(command.regionPattern, "regionPattern");
	}

	private static void ValidateMakerBodyCommand(RuntimeCommand command)
	{
		if (string.IsNullOrEmpty(command.characterId))
		{
			throw new InvalidOperationException("Maker body-render actions require an exact characterId from inventory.");
		}
		if (MakerBodyMutatingActions.Contains(command.action) || command.action == "maker-body-render-save-preset")
		{
			if (command.expectedTargetCount != 1)
			{
				throw new InvalidOperationException("Maker body-render mutations require expectedTargetCount=1.");
			}
			if (string.IsNullOrEmpty(command.expectedMakerBodyRenderDigest))
			{
				throw new InvalidOperationException("expectedMakerBodyRenderDigest is required. Run maker-body-render-get or inventory again.");
			}
		}
		if (command.action == "maker-body-render-set")
		{
			if (!command.setSkinMainColor && !command.setSkinSubColor && !command.setSkinGlossPower)
			{
				throw new InvalidOperationException("maker-body-render-set must select at least one field.");
			}
			if (command.setSkinMainColor)
			{
				ValidateUnitColor(command.skinMainR, command.skinMainG, command.skinMainB, command.skinMainA, "skinMainColor");
			}
			if (command.setSkinSubColor)
			{
				ValidateUnitColor(command.skinSubR, command.skinSubG, command.skinSubB, command.skinSubA, "skinSubColor");
			}
			if (command.setSkinGlossPower)
			{
				ValidateUnitFloat(command.skinGlossPower, "skinGlossPower");
			}
		}
		if (command.action == "maker-body-render-load-preset" || command.action == "maker-body-render-save-preset")
		{
			ValidatePresetName(command.presetName);
			ValidateOptionalSha256(command.presetSha256);
		}
	}

	private static void ValidateMakerNativeAnatomyCommand(RuntimeCommand command)
	{
		if (string.IsNullOrEmpty(command.characterId))
		{
			throw new InvalidOperationException("Maker anatomy actions require an exact characterId from inventory.");
		}
		if (MakerNativeAnatomyMutatingActions.Contains(command.action) || command.action == "maker-anatomy-save-preset")
		{
			if (command.expectedTargetCount != 1)
			{
				throw new InvalidOperationException("Maker anatomy mutations require expectedTargetCount=1.");
			}
			if (string.IsNullOrEmpty(command.expectedNativeAnatomyDigest))
			{
				throw new InvalidOperationException("expectedNativeAnatomyDigest is required. Run maker-anatomy-get or inventory again.");
			}
		}
		if (command.action == "maker-anatomy-set")
		{
			if (command.nativeAnatomy == null || (command.nativeAnatomy.nativeBody == null && (command.nativeAnatomy.abmxResidual == null || command.nativeAnatomy.abmxResidual.Length == 0)))
			{
				throw new InvalidOperationException("maker-anatomy-set requires nativeAnatomy.nativeBody and/or at least one ABMX residual.");
			}
			if (command.nativeAnatomy.nativeBody != null)
			{
				ValidateNativeBodyStateStructure(command.nativeAnatomy.nativeBody);
			}
			ValidateAbmxResidual(command.nativeAnatomy.abmxResidual);
		}
		if (command.action == "maker-anatomy-load-preset" || command.action == "maker-anatomy-save-preset" || command.action == "maker-anatomy-load-legacy-body-preset")
		{
			ValidatePresetName(command.presetName);
			ValidateOptionalSha256(command.presetSha256);
		}
	}

	private static void ValidateNativeBodyStateStructure(MakerNativeBodyState state)
	{
		if (state == null)
		{
			throw new InvalidOperationException("nativeBody is required.");
		}
		if (state.shapeValueBody == null || state.shapeValueBody.Length != NativeBodyShapeNames.Length)
		{
			throw new InvalidOperationException("nativeBody.shapeValueBody must contain exactly " + NativeBodyShapeNames.Length + " original Maker values.");
		}
		if (state.shapeValueBodyNames == null || state.shapeValueBodyNames.Length != NativeBodyShapeNames.Length || !state.shapeValueBodyNames.SequenceEqual(NativeBodyShapeNames))
		{
			throw new InvalidOperationException("nativeBody.shapeValueBodyNames does not match the frozen original Maker parameter order.");
		}
		ValidateUnitArray(state.shapeValueBody, "nativeBody.shapeValueBody");
		ValidateUnitFloat(state.bustSoftness, "nativeBody.bustSoftness");
		ValidateUnitFloat(state.bustWeight, "nativeBody.bustWeight");
		if (state.typeBone < 0 || state.typeBone > 1)
		{
			throw new InvalidOperationException("nativeBody.typeBone must be 0 or 1.");
		}
		ValidateCatalogId(state.skinId, "nativeBody.skinId");
		ValidateCatalogId(state.detailId, "nativeBody.detailId");
		ValidateFiniteFloat(state.detailPower, "nativeBody.detailPower");
		ValidateFiniteArrayExact(state.skinMainColor, 4, "nativeBody.skinMainColor");
		ValidateFiniteArrayExact(state.skinSubColor, 4, "nativeBody.skinSubColor");
		ValidateFiniteFloat(state.skinGlossPower, "nativeBody.skinGlossPower");
		ValidateCatalogArray(state.paintId, 2, "nativeBody.paintId");
		ValidateFiniteArrayExact(state.paintColor, 8, "nativeBody.paintColor");
		ValidateCatalogArray(state.paintLayoutId, 2, "nativeBody.paintLayoutId");
		ValidateFiniteArrayExact(state.paintLayout, 8, "nativeBody.paintLayout");
		ValidateCatalogId(state.sunburnId, "nativeBody.sunburnId");
		ValidateFiniteArrayExact(state.sunburnColor, 4, "nativeBody.sunburnColor");
		ValidateCatalogId(state.nipId, "nativeBody.nipId");
		ValidateFiniteArrayExact(state.nipColor, 4, "nativeBody.nipColor");
		ValidateFiniteFloat(state.nipGlossPower, "nativeBody.nipGlossPower");
		ValidateFiniteFloat(state.areolaSize, "nativeBody.areolaSize");
		ValidateCatalogId(state.underhairId, "nativeBody.underhairId");
		ValidateFiniteArrayExact(state.underhairColor, 4, "nativeBody.underhairColor");
		ValidateFiniteArrayExact(state.nailColor, 4, "nativeBody.nailColor");
		ValidateFiniteFloat(state.nailGlossPower, "nativeBody.nailGlossPower");
	}

	private static void ValidateNativeBodyStateAgainstBaseline(MakerNativeBodyState state, MakerNativeBodyState baseline)
	{
		ValidateNativeBodyStateStructure(state);
		ValidateNativeBodyStateStructure(baseline);
		ValidateUnitFloatOrPreserved(state.detailPower, baseline.detailPower, "nativeBody.detailPower");
		ValidateUnitArrayOrPreserved(state.skinMainColor, baseline.skinMainColor, "nativeBody.skinMainColor");
		ValidateUnitArrayOrPreserved(state.skinSubColor, baseline.skinSubColor, "nativeBody.skinSubColor");
		ValidateUnitFloatOrPreserved(state.skinGlossPower, baseline.skinGlossPower, "nativeBody.skinGlossPower");
		ValidateUnitArrayOrPreserved(state.paintColor, baseline.paintColor, "nativeBody.paintColor");
		ValidateUnitArrayOrPreserved(state.paintLayout, baseline.paintLayout, "nativeBody.paintLayout");
		ValidateUnitArrayOrPreserved(state.sunburnColor, baseline.sunburnColor, "nativeBody.sunburnColor");
		ValidateUnitArrayOrPreserved(state.nipColor, baseline.nipColor, "nativeBody.nipColor");
		ValidateUnitFloatOrPreserved(state.nipGlossPower, baseline.nipGlossPower, "nativeBody.nipGlossPower");
		ValidateUnitFloatOrPreserved(state.areolaSize, baseline.areolaSize, "nativeBody.areolaSize");
		ValidateUnitArrayOrPreserved(state.underhairColor, baseline.underhairColor, "nativeBody.underhairColor");
		ValidateUnitArrayOrPreserved(state.nailColor, baseline.nailColor, "nativeBody.nailColor");
		ValidateUnitFloatOrPreserved(state.nailGlossPower, baseline.nailGlossPower, "nativeBody.nailGlossPower");
	}

	private static void ValidateFiniteFloat(float value, string label)
	{
		if (float.IsNaN(value) || float.IsInfinity(value) || Math.Abs(value) > 1000f)
		{
			throw new InvalidOperationException(label + " must be finite and inside the absolute safety cap of 1000.");
		}
	}

	private static void ValidateFiniteArrayExact(float[] values, int length, string label)
	{
		if (values == null || values.Length != length)
		{
			throw new InvalidOperationException(label + " must contain exactly " + length + " values.");
		}
		for (int i = 0; i < values.Length; i++) ValidateFiniteFloat(values[i], label + "[" + i + "]");
	}

	private static void ValidateUnitFloatOrPreserved(float value, float baseline, string label)
	{
		ValidateFiniteFloat(value, label);
		if (value >= 0f && value <= 1f)
		{
			return;
		}
		if (!float.IsNaN(baseline) && !float.IsInfinity(baseline) && Math.Abs(value - baseline) <= 0.000001f)
		{
			return;
		}
		throw new InvalidOperationException(label + " must be inside 0..1 or exactly preserve the fresh runtime baseline.");
	}

	private static void ValidateUnitArrayOrPreserved(float[] values, float[] baseline, string label)
	{
		if (values == null || baseline == null || values.Length != baseline.Length)
		{
			throw new InvalidOperationException(label + " does not match the fresh runtime baseline length.");
		}
		for (int i = 0; i < values.Length; i++) ValidateUnitFloatOrPreserved(values[i], baseline[i], label + "[" + i + "]");
	}

	private static void ValidateAbmxResidual(AbmxBoneState[] residual)
	{
		if (residual == null)
		{
			return;
		}
		if (residual.Length > 64)
		{
			throw new InvalidOperationException("ABMX residual exceeds the 64-bone safety limit.");
		}
		HashSet<string> names = new HashSet<string>(StringComparer.Ordinal);
		foreach (AbmxBoneState bone in residual)
		{
			if (bone == null || string.IsNullOrEmpty(bone.boneName) || bone.boneName.Length > 128 || bone.boneName.IndexOfAny(new char[3] { '\r', '\n', '\0' }) >= 0)
			{
				throw new InvalidOperationException("Every ABMX residual requires a safe boneName up to 128 characters.");
			}
			if (!names.Add(bone.boneName))
			{
				throw new InvalidOperationException("Duplicate ABMX boneName: " + bone.boneName);
			}
			if (bone.coordinateSpecific)
			{
				throw new InvalidOperationException("The unified anatomy controller only writes card-wide ABMX residuals; coordinate-specific ABMX data remains read-only.");
			}
			ValidateVectorRange(bone.scale, 3, 0.75f, 1.25f, "ABMX " + bone.boneName + " scale");
			ValidateRange(bone.length, 0.8f, 1.2f, "ABMX " + bone.boneName + " length");
			ValidateVectorRange(bone.position, 3, -0.05f, 0.05f, "ABMX " + bone.boneName + " position");
			ValidateVectorRange(bone.rotation, 3, -15f, 15f, "ABMX " + bone.boneName + " rotation");
		}
	}

	private static void ValidateUnitArray(float[] values, string label)
	{
		if (values == null)
		{
			throw new InvalidOperationException(label + " is required.");
		}
		for (int i = 0; i < values.Length; i++) ValidateUnitFloat(values[i], label + "[" + i + "]");
	}

	private static void ValidateUnitArrayExact(float[] values, int length, string label)
	{
		if (values == null || values.Length != length)
		{
			throw new InvalidOperationException(label + " must contain exactly " + length + " values.");
		}
		ValidateUnitArray(values, label);
	}

	private static void ValidateFlatColors(float[] values, int colorCount, string label)
	{
		ValidateUnitArrayExact(values, colorCount * 4, label);
	}

	private static void ValidateCatalogArray(int[] values, int length, string label)
	{
		if (values == null || values.Length != length)
		{
			throw new InvalidOperationException(label + " must contain exactly " + length + " values.");
		}
		for (int i = 0; i < values.Length; i++) ValidateCatalogId(values[i], label + "[" + i + "]");
	}

	private static void ValidateCatalogId(int value, string label)
	{
		if (value < 0 || value > 999999)
		{
			throw new InvalidOperationException(label + " is outside the safe original Maker catalog range.");
		}
	}

	private static void ValidateVectorRange(float[] values, int length, float minimum, float maximum, string label)
	{
		if (values == null || values.Length != length)
		{
			throw new InvalidOperationException(label + " must contain exactly " + length + " values.");
		}
		for (int i = 0; i < values.Length; i++) ValidateRange(values[i], minimum, maximum, label + "[" + i + "]");
	}

	private static void ValidateRange(float value, float minimum, float maximum, string label)
	{
		ValidateFinite(value);
		if (value < minimum || value > maximum)
		{
			throw new InvalidOperationException(label + " must be inside " + minimum.ToString(CultureInfo.InvariantCulture) + ".." + maximum.ToString(CultureInfo.InvariantCulture) + ".");
		}
	}

	private static void ValidatePattern(string value, string label)
	{
		if (string.IsNullOrEmpty(value) || (value.Length <= 256 && value.IndexOf('\r') < 0 && value.IndexOf('\n') < 0 && value.IndexOf('\0') < 0))
		{
			return;
		}
		throw new InvalidOperationException(label + " must be a safe wildcard up to 256 characters.");
	}

	private static void ValidateFileName(string value)
	{
		if (string.IsNullOrEmpty(value) || value.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || value.Contains("/") || value.Contains("\\"))
		{
			throw new InvalidOperationException("Value is not a safe file name: " + value);
		}
	}

	private RuntimeModel BuildRuntimeModel()
	{
		List<ChaControl> list = new List<ChaControl>();
		List<string> list2 = new List<string>();
		try
		{
			ChaControl characterControl = MakerAPI.GetCharacterControl();
			if ((Object)(object)characterControl != (Object)null)
			{
				list.Add(characterControl);
				list2.Add("MakerAPI");
			}
		}
		catch
		{
		}
		ChaControl[] array = Object.FindObjectsOfType<ChaControl>();
		if (array != null && array.Length != 0)
		{
			list.AddRange(array.Where((ChaControl character) => (Object)(object)character != (Object)null && ((Component)character).gameObject.activeInHierarchy));
			list2.Add("FindObjectsOfType(active)");
		}
		if (list.Count == 0)
		{
			ChaControl[] array2 = Resources.FindObjectsOfTypeAll<ChaControl>();
			if (array2 != null && array2.Length != 0)
			{
				list.AddRange(array2.Where((ChaControl character) => (Object)(object)character != (Object)null && (Object)(object)((Component)character).gameObject != (Object)null && ((Component)character).gameObject.activeInHierarchy));
				list2.Add("Resources.FindObjectsOfTypeAll(active-fallback)");
			}
		}
		ChaControl[] array3 = (from character in list
			group character by ((Object)character).GetInstanceID() into @group
			select @group.First()).OrderBy((ChaControl character) => ((Object)character).name, StringComparer.Ordinal).ThenBy((ChaControl character) => ((Object)character).GetInstanceID()).ToArray();
		RuntimeModel runtimeModel = new RuntimeModel
		{
			DiscoveryRoute = ((list2.Count == 0) ? "none" : string.Join("+", list2.Distinct().ToArray()))
		};
		ChaControl[] array4 = array3;
		foreach (ChaControl val in array4)
		{
			MaterialEditorCharaController charaController = MaterialEditorPlugin.GetCharaController(val);
			if ((Object)(object)charaController == (Object)null)
			{
				throw new InvalidOperationException("MaterialEditor controller is missing on active character: " + ((Object)val).name);
			}
			CharacterTarget characterTarget = new CharacterTarget
			{
				Character = val,
				Controller = charaController,
				Id = CharacterId(val)
			};
			AddMaterialEditorObjects(characterTarget, runtimeModel);
			runtimeModel.Characters.Add(characterTarget);
		}
		ValidateUniqueStorageOwnership(runtimeModel);
		runtimeModel.InventoryId = ComputeInventoryId(runtimeModel);
		return runtimeModel;
	}

	private static void AddMaterialEditorObjects(CharacterTarget characterTarget, RuntimeModel model)
	{
		ChaControl character = characterTarget.Character;
		Dictionary<int, string> rendererOwners = new Dictionary<int, string>();
		GameObject[] array = (GameObject[])(((object)((ChaInfo)character).objClothes) ?? ((object)new GameObject[0]));
		for (int i = 0; i < array.Length; i++)
		{
			if ((Object)(object)array[i] != (Object)null)
			{
				AddMaterialObject(characterTarget, model, rendererOwners, "Clothing", i, SlotLabel("Clothing", i), array[i], MaterialAPI.GetRendererList(array[i]), (Renderer renderer) => "clothing");
			}
		}
		GameObject[] array2;
		try
		{
			array2 = (GameObject[])(((object)AccessoriesApi.GetAccessoryObjects(character)) ?? ((object)new GameObject[0]));
		}
		catch
		{
			array2 = (GameObject[])(object)new GameObject[0];
		}
		for (int num = 0; num < array2.Length; num++)
		{
			if ((Object)(object)array2[num] != (Object)null)
			{
				AddMaterialObject(characterTarget, model, rendererOwners, "Accessory", num, "accessory-" + num.ToString("D2", CultureInfo.InvariantCulture), array2[num], MaterialAPI.GetRendererList(array2[num]), (Renderer renderer) => "accessory");
			}
		}
		GameObject[] array3 = (GameObject[])(((object)((ChaInfo)character).objHair) ?? ((object)new GameObject[0]));
		for (int num2 = 0; num2 < array3.Length; num2++)
		{
			if ((Object)(object)array3[num2] != (Object)null)
			{
				AddMaterialObject(characterTarget, model, rendererOwners, "Hair", num2, "hair-" + num2.ToString("D2", CultureInfo.InvariantCulture), array3[num2], MaterialAPI.GetRendererList(array3[num2]), (Renderer renderer) => "hair");
			}
		}
		GameObject gameObject = ((Component)character).gameObject;
		GameObject bodyRoot = ((ChaInfo)character).objBody;
		GameObject headRoot = ((ChaInfo)character).objHead;
		Renderer[] candidateRenderers = (from renderer in GetCharacterOwnedRenderers(character)
			where (Object)(object)renderer != (Object)null && !rendererOwners.ContainsKey(((Object)renderer).GetInstanceID())
			select renderer).ToArray();
		AddMaterialObject(characterTarget, model, rendererOwners, "Character", 0, "character-materials", gameObject, candidateRenderers, (Renderer renderer) => CharacterRegion(renderer, bodyRoot, headRoot));
	}

	private static Renderer[] GetCompleteRenderers(GameObject root)
	{
		if ((Object)(object)root == (Object)null)
		{
			return new Renderer[0];
		}
		return root.GetComponentsInChildren<Renderer>(true).Where((Renderer renderer) => (Object)(object)renderer != (Object)null).GroupBy((Renderer renderer) => ((Object)renderer).GetInstanceID()).Select((IGrouping<int, Renderer> group) => group.First()).ToArray();
	}

	private static bool IsMaterialEditorCharacterObjectRoot(ChaControl character, GameObject value)
	{
		if ((Object)(object)character == (Object)null || (Object)(object)value == (Object)null)
		{
			return false;
		}
		if ((Object)(object)((Component)character).gameObject == (Object)(object)value)
		{
			return true;
		}
		GameObject objBody = ((ChaInfo)character).objBody;
		GameObject objHead = ((ChaInfo)character).objHead;
		return (Object)(object)objBody == (Object)(object)value || (Object)(object)objHead == (Object)(object)value;
	}

	private static Renderer[] GetCharacterOwnedRenderers(ChaControl character)
	{
		if ((Object)(object)character == (Object)null)
		{
			return new Renderer[0];
		}
		HashSet<int> excluded = new HashSet<int>();
		GameObject[] objClothes = (GameObject[])(((object)((ChaInfo)character).objClothes) ?? ((object)new GameObject[0]));
		GameObject[] objHair = (GameObject[])(((object)((ChaInfo)character).objHair) ?? ((object)new GameObject[0]));
		GameObject[] accessoryObjects;
		try
		{
			accessoryObjects = (GameObject[])(((object)AccessoriesApi.GetAccessoryObjects(character)) ?? ((object)new GameObject[0]));
		}
		catch
		{
			accessoryObjects = (GameObject[])(object)new GameObject[0];
		}
		foreach (GameObject root in objClothes.Concat(objHair).Concat(accessoryObjects))
		{
			foreach (Renderer renderer in GetCompleteRenderers(root))
			{
				excluded.Add(((Object)renderer).GetInstanceID());
			}
		}
		return GetCompleteRenderers(((Component)character).gameObject).Where((Renderer renderer) => !excluded.Contains(((Object)renderer).GetInstanceID())).ToArray();
	}

	private static void AddMaterialObject(CharacterTarget characterTarget, RuntimeModel model, Dictionary<int, string> rendererOwners, string objectType, int slot, string slotLabel, GameObject root, IEnumerable<Renderer> candidateRenderers, Func<Renderer, string> regionSelector)
	{
		//IL_002c: Unknown result type (might be due to invalid IL or missing references)
		//IL_0031: Unknown result type (might be due to invalid IL or missing references)
		WearableTarget wearableTarget = new WearableTarget();
		wearableTarget.Character = characterTarget;
		wearableTarget.ObjectTypeName = objectType;
		wearableTarget.ObjectType = ParseObjectType(objectType);
		wearableTarget.Slot = slot;
		wearableTarget.SlotLabel = slotLabel;
		wearableTarget.Root = root;
		wearableTarget.Id = characterTarget.Id + "/" + objectType.ToLowerInvariant() + "/" + slot.ToString(CultureInfo.InvariantCulture);
		WearableTarget wearableTarget2 = wearableTarget;
		Renderer[] array = candidateRenderers.Where((Renderer renderer) => (Object)(object)renderer != (Object)null).OrderBy((Renderer renderer) => TransformPath(((Component)characterTarget.Character).transform, ((Component)renderer).transform), StringComparer.Ordinal).ThenBy((Renderer renderer) => NormalizeName(((Object)renderer).name), StringComparer.Ordinal)
			.ToArray();
		Dictionary<string, MaterialTarget> dictionary = new Dictionary<string, MaterialTarget>(StringComparer.Ordinal);
		for (int num = 0; num < array.Length; num++)
		{
			Renderer val = array[num];
			if (rendererOwners.TryGetValue(((Object)val).GetInstanceID(), out var value))
			{
				throw new InvalidOperationException("Renderer has more than one MaterialEditor owner: " + TransformPath(((Component)characterTarget.Character).transform, ((Component)val).transform) + " owners=" + value + "," + wearableTarget2.Id);
			}
			rendererOwners.Add(((Object)val).GetInstanceID(), wearableTarget2.Id);
			RendererTarget rendererTarget = new RendererTarget
			{
				Wearable = wearableTarget2,
				Renderer = val,
				Id = wearableTarget2.Id + "/r" + num.ToString("D3", CultureInfo.InvariantCulture),
				Path = TransformPath(((Component)characterTarget.Character).transform, ((Component)val).transform),
				Region = regionSelector(val)
			};
			Material[] array2 = val.sharedMaterials ?? new Material[0];
			for (int num2 = 0; num2 < array2.Length; num2++)
			{
				Material val2 = array2[num2];
				if (!((Object)(object)val2 == (Object)null))
				{
					string text = NormalizeName(((Object)val2).name);
					if (!dictionary.TryGetValue(text, out var value2))
					{
						value2 = new MaterialTarget
						{
							Wearable = wearableTarget2,
							Name = text,
							Role = MaterialRole(objectType, text),
							Primary = val2
						};
						dictionary.Add(text, value2);
					}
					BindingTarget item = new BindingTarget
					{
						RendererTarget = rendererTarget,
						Material = val2,
						MaterialSlot = num2
					};
					rendererTarget.Bindings.Add(item);
					value2.Bindings.Add(item);
					if (PreferPrimaryBinding(item, value2))
					{
						value2.Primary = val2;
					}
				}
			}
			wearableTarget2.Renderers.Add(rendererTarget);
			model.Renderers.Add(rendererTarget);
		}
		int num3 = 0;
		foreach (MaterialTarget item2 in dictionary.Values.OrderBy((MaterialTarget materialTarget) => materialTarget.Name, StringComparer.Ordinal))
		{
			item2.Id = wearableTarget2.Id + "/m" + num3.ToString("D3", CultureInfo.InvariantCulture);
			num3++;
			wearableTarget2.Materials.Add(item2);
			model.Materials.Add(item2);
		}
		characterTarget.Wearables.Add(wearableTarget2);
		model.Wearables.Add(wearableTarget2);
	}

	private static bool PreferPrimaryBinding(BindingTarget candidate, MaterialTarget target)
	{
		BindingTarget current = target.Bindings.FirstOrDefault((BindingTarget binding) => (Object)(object)binding.Material == (Object)(object)target.Primary);
		if (current == null)
		{
			return true;
		}
		int num = BindingVisibilityRank(candidate);
		int num2 = BindingVisibilityRank(current);
		if (num != num2)
		{
			return num > num2;
		}
		return string.CompareOrdinal(candidate.RendererTarget.Path, current.RendererTarget.Path) < 0;
	}

	private static int BindingVisibilityRank(BindingTarget binding)
	{
		if (binding == null || binding.RendererTarget == null || (Object)(object)binding.RendererTarget.Renderer == (Object)null)
		{
			return -1;
		}
		Renderer renderer = binding.RendererTarget.Renderer;
		return (((Component)renderer).gameObject.activeInHierarchy ? 2 : 0) + (renderer.enabled ? 1 : 0);
	}

	private static string MaterialRole(string objectType, string materialName)
	{
		if (objectType != "Character")
		{
			return objectType.ToLowerInvariant();
		}
		string text = (materialName ?? string.Empty).ToLowerInvariant().Replace('-', '_').Replace(' ', '_');
		if (ContainsAny(text, "sclera_back", "white_back", "eye_back")) return "eye-sclera-backer";
		if (ContainsAny(text, "eye_high", "eyehigh", "hitomi_hi")) return "eye-highlight";
		if (ContainsAny(text, "eye_overlay", "eyeover", "hitomi_over")) return "eye-overlay";
		if (ContainsAny(text, "eyeline_low", "lower_eyeline", "eyeline_lower")) return "eye-line-lower";
		if (ContainsAny(text, "eyeline", "upper_eyeline", "eyelash")) return "eye-line-upper";
		if (ContainsAny(text, "sclera", "white_of_eye", "sirome")) return "eye-sclera";
		if (ContainsAny(text, "iris", "pupil", "hitomi", "_eye")) return "eye-iris";
		if (ContainsAny(text, "brow", "mayuge")) return "face-brow";
		if (ContainsAny(text, "expression", "cheek", "blush", "hoho", "facepaint")) return "face-blush-expression";
		if (ContainsAny(text, "tongue", "sita")) return "mouth-tongue";
		if (ContainsAny(text, "tooth", "teeth")) return "mouth-teeth";
		if (ContainsAny(text, "mouth", "lip")) return "mouth-interior";
		if (ContainsAny(text, "body", "cf_m_body", "skin_body")) return "body-skin";
		if (ContainsAny(text, "face", "head", "skin_face")) return "face-skin";
		return "character-other";
	}

	private static bool ContainsAny(string value, params string[] needles)
	{
		return needles.Any((string needle) => value.IndexOf(needle, StringComparison.Ordinal) >= 0);
	}

	private static string CharacterRegion(Renderer renderer, GameObject bodyRoot, GameObject headRoot)
	{
		if ((Object)(object)headRoot != (Object)null && IsDescendantOrSelf(headRoot.transform, ((Component)renderer).transform))
		{
			return "head";
		}
		if ((Object)(object)bodyRoot != (Object)null && IsDescendantOrSelf(bodyRoot.transform, ((Component)renderer).transform))
		{
			return "body";
		}
		return "character-other";
	}

	private static bool IsDescendantOrSelf(Transform root, Transform value)
	{
		Transform val = value;
		while ((Object)(object)val != (Object)null)
		{
			if ((Object)(object)val == (Object)(object)root)
			{
				return true;
			}
			val = val.parent;
		}
		return false;
	}

	private static void ValidateUniqueStorageOwnership(RuntimeModel model)
	{
		string[] array = (from item in model.Renderers
			group item by ((Object)item.Renderer).GetInstanceID() into @group
			where @group.Count() != 1
			select @group.Key.ToString(CultureInfo.InvariantCulture)).ToArray();
		if (array.Length != 0)
		{
			throw new InvalidOperationException("Duplicate renderer ownership detected: " + string.Join(",", array));
		}
		string[] array2 = (from @group in model.Materials.GroupBy((MaterialTarget item) => item.Wearable.Character.Id + "|" + item.Wearable.ObjectTypeName + "|" + item.Wearable.Slot.ToString(CultureInfo.InvariantCulture) + "|" + item.Name, StringComparer.Ordinal)
			where @group.Count() != 1
			select @group.Key).ToArray();
		if (array2.Length != 0)
		{
			throw new InvalidOperationException("Duplicate MaterialEditor storage keys detected: " + string.Join(",", array2));
		}
		string[] array3 = (from item in model.Renderers
			where item.Wearable.ObjectTypeName == "Character" && !CharacterRegions.Contains(item.Region)
			select item.Id + "=" + item.Region).ToArray();
		if (array3.Length != 0)
		{
			throw new InvalidOperationException("Invalid Character renderer region classification: " + string.Join(",", array3));
		}
	}

	private static ObjectType ParseObjectType(string value)
	{
		//IL_0011: Unknown result type (might be due to invalid IL or missing references)
		return (ObjectType)Enum.Parse(typeof(ObjectType), value, ignoreCase: false);
	}

	private static string SlotLabel(string objectType, int slot)
	{
		if (objectType == "Clothing" && slot >= 0 && slot < ClothingLabels.Length)
		{
			return ClothingLabels[slot];
		}
		return objectType.ToLowerInvariant() + "-" + slot.ToString("D2", CultureInfo.InvariantCulture);
	}

	private static string ComputeInventoryId(RuntimeModel model)
	{
		StringBuilder stringBuilder = new StringBuilder();
		foreach (CharacterTarget item in model.Characters.OrderBy((CharacterTarget item) => item.Id, StringComparer.Ordinal))
		{
			stringBuilder.Append(item.Id).Append('|').Append(((Object)item.Character).GetInstanceID())
				.Append('\n');
			foreach (WearableTarget item2 in item.Wearables.OrderBy((WearableTarget item) => item.Id, StringComparer.Ordinal))
			{
				stringBuilder.Append(item2.Id).Append('|').Append(item2.ObjectTypeName)
					.Append('|')
					.Append(item2.Slot)
					.Append('|')
					.Append(CoordinateIndexForObject(item2))
					.Append('|')
					.Append(((Object)item2.Root).GetInstanceID())
					.Append('|')
					.Append(NormalizeName(((Object)item2.Root).name))
					.Append('\n');
				foreach (RendererTarget item3 in item2.Renderers.OrderBy((RendererTarget item) => item.Id, StringComparer.Ordinal))
				{
					stringBuilder.Append(item3.Id).Append('|').Append(((Object)item3.Renderer).GetInstanceID())
						.Append('|')
						.Append(item3.Region)
						.Append('|')
						.Append(item3.Path)
						.Append('|');
					Mesh mesh = GetMesh(item3.Renderer);
					stringBuilder.Append(((Object)(object)mesh == (Object)null) ? (-1) : mesh.vertexCount).Append('|').Append(((Object)(object)mesh == (Object)null) ? (-1) : mesh.subMeshCount)
						.Append('|');
					foreach (BindingTarget item4 in item3.Bindings.OrderBy((BindingTarget item) => item.MaterialSlot))
					{
						stringBuilder.Append(item4.MaterialSlot).Append(':').Append(NormalizeName(((Object)item4.Material).name))
							.Append(',');
					}
					stringBuilder.Append('\n');
				}
			}
		}
		return "inv-" + Sha256Text(stringBuilder.ToString()).Substring(0, 24).ToLowerInvariant();
	}

	private static Mesh GetMesh(Renderer renderer)
	{
		SkinnedMeshRenderer val = (SkinnedMeshRenderer)(object)((renderer is SkinnedMeshRenderer) ? renderer : null);
		if ((Object)(object)val != (Object)null)
		{
			return val.sharedMesh;
		}
		MeshFilter component = ((Component)renderer).GetComponent<MeshFilter>();
		if (!((Object)(object)component == (Object)null))
		{
			return component.sharedMesh;
		}
		return null;
	}

	private static CharacterState[] CaptureCharacters(RuntimeModel model)
	{
		return model.Characters.Select(CaptureCharacter).ToArray();
	}

	private static CharacterState CaptureCharacter(CharacterTarget target)
	{
		return new CharacterState
		{
			characterId = target.Id,
			name = ((Object)target.Character).name,
			instanceId = ((Object)target.Character).GetInstanceID(),
			coordinateIndex = target.Controller.CurrentCoordinateIndex,
			objects = target.Wearables.Select(CaptureWearable).ToArray(),
			wearables = target.Wearables.Where((WearableTarget item) => item.ObjectTypeName != "Character").Select(CaptureWearable).ToArray(),
			makerBodyRender = CaptureMakerBodyRenderState(target),
			makerNativeAnatomy = CaptureMakerNativeAnatomyState(target)
		};
	}

	private static CharacterTarget RequireCharacter(RuntimeModel model, string characterId)
	{
		CharacterTarget characterTarget = model.Characters.SingleOrDefault((CharacterTarget target) => target.Id == characterId);
		if (characterTarget == null)
		{
			throw new InvalidOperationException("Exact characterId is not active: " + characterId);
		}
		return characterTarget;
	}

	private static MakerBodyRenderState CaptureMakerBodyRenderState(CharacterTarget target)
	{
		ChaFileBody body = target.Character.chaFile.custom.body;
		MakerBodyRenderState makerBodyRenderState = new MakerBodyRenderState
		{
			characterId = target.Id,
			skinMainColor = ColorArray(body.skinMainColor),
			skinSubColor = ColorArray(body.skinSubColor),
			skinGlossPower = body.skinGlossPower
		};
		makerBodyRenderState.stateDigest = ComputeMakerBodyRenderDigest(makerBodyRenderState);
		return makerBodyRenderState;
	}

	private static float[] ColorArray(Color value)
	{
		return new float[4] { value.r, value.g, value.b, value.a };
	}

	private static Color ColorFromArray(float[] value, string label)
	{
		ValidateColorArray(value, label);
		return new Color(value[0], value[1], value[2], value[3]);
	}

	private static string ComputeMakerBodyRenderDigest(MakerBodyRenderState state)
	{
		return "mbr-" + Sha256Text(string.Join(",", state.skinMainColor.Select(FormatFloat).ToArray()) + "|" + string.Join(",", state.skinSubColor.Select(FormatFloat).ToArray()) + "|" + FormatFloat(state.skinGlossPower)).Substring(0, 24).ToLowerInvariant();
	}

	private static MakerNativeAnatomyState CaptureMakerNativeAnatomyState(CharacterTarget target)
	{
		int excludedCoordinateSpecific;
		MakerNativeAnatomyState state = new MakerNativeAnatomyState
		{
			characterId = target.Id,
			nativeBody = CaptureMakerNativeBodyState(target.Character.chaFile.custom.body),
			abmxResidual = CaptureAbmxResidual(target.Character, out excludedCoordinateSpecific),
			excludedCoordinateSpecificAbmxCount = excludedCoordinateSpecific
		};
		state.stateDigest = ComputeMakerNativeAnatomyDigest(state);
		return state;
	}

	private static MakerNativeBodyState CaptureMakerNativeBodyState(ChaFileBody body)
	{
		return new MakerNativeBodyState
		{
			shapeValueBodyNames = NativeBodyShapeNames.ToArray(),
			shapeValueBody = body.shapeValueBody.ToArray(),
			bustSoftness = body.bustSoftness,
			bustWeight = body.bustWeight,
			typeBone = body.typeBone,
			skinId = body.skinId,
			detailId = body.detailId,
			detailPower = body.detailPower,
			skinMainColor = ColorArray(body.skinMainColor),
			skinSubColor = ColorArray(body.skinSubColor),
			skinGlossPower = body.skinGlossPower,
			paintId = body.paintId.ToArray(),
			paintColor = FlattenColors(body.paintColor),
			paintLayoutId = body.paintLayoutId.ToArray(),
			paintLayout = FlattenVectors(body.paintLayout),
			sunburnId = body.sunburnId,
			sunburnColor = ColorArray(body.sunburnColor),
			nipId = body.nipId,
			nipColor = ColorArray(body.nipColor),
			nipGlossPower = body.nipGlossPower,
			areolaSize = body.areolaSize,
			underhairId = body.underhairId,
			underhairColor = ColorArray(body.underhairColor),
			nailColor = ColorArray(body.nailColor),
			nailGlossPower = body.nailGlossPower,
			drawAddLine = body.drawAddLine
		};
	}

	private static float[] FlattenColors(Color[] colors)
	{
		return colors.SelectMany(ColorArray).ToArray();
	}

	private static float[] FlattenVectors(Vector4[] vectors)
	{
		return vectors.SelectMany((Vector4 value) => new float[4] { value.x, value.y, value.z, value.w }).ToArray();
	}

	private static AbmxBoneState[] CaptureAbmxResidual(ChaControl character, out int excludedCoordinateSpecific)
	{
		excludedCoordinateSpecific = 0;
		BoneController controller = ((Component)character).GetComponent<BoneController>();
		if ((Object)(object)controller == (Object)null)
		{
			return new AbmxBoneState[0];
		}
		List<AbmxBoneState> states = new List<AbmxBoneState>();
		foreach (BoneModifier modifier in controller.Modifiers.OrderBy((BoneModifier item) => item.BoneName, StringComparer.Ordinal))
		{
			if (modifier.IsCoordinateSpecific())
			{
				excludedCoordinateSpecific++;
				continue;
			}
			if (modifier.IsEmpty() || !IsSafeBodyBone(character, modifier.BoneName))
			{
				continue;
			}
			BoneModifierData data = modifier.CoordinateModifiers[0];
			states.Add(new AbmxBoneState
			{
				boneName = modifier.BoneName,
				scale = Vector3Array(data.ScaleModifier),
				length = data.LengthModifier,
				position = Vector3Array(data.PositionModifier),
				rotation = Vector3Array(data.RotationModifier),
				coordinateSpecific = false
			});
		}
		return states.ToArray();
	}

	private static float[] Vector3Array(Vector3 value)
	{
		return new float[3] { value.x, value.y, value.z };
	}

	private static string ComputeMakerNativeAnatomyDigest(MakerNativeAnatomyState state)
	{
		MakerNativeAnatomyPreset canonical = new MakerNativeAnatomyPreset
		{
			schema = "kkchara.native-anatomy-preset.v1",
			name = string.Empty,
			nativeBody = state.nativeBody,
			abmxResidual = state.abmxResidual ?? new AbmxBoneState[0]
		};
		return "mna-" + Sha256Text(ResponseJson.Serialize(canonical)).Substring(0, 24).ToLowerInvariant();
	}

	private static WearableState CaptureWearable(WearableTarget target)
	{
		return new WearableState
		{
			objectId = target.Id,
			objectType = target.ObjectTypeName,
			slot = target.Slot,
			slotLabel = target.SlotLabel,
			coordinateIndex = CoordinateIndexForObject(target),
			rootName = NormalizeName(((Object)target.Root).name),
			rootPath = TransformPath(((Component)target.Character.Character).transform, target.Root.transform),
			active = target.Root.activeInHierarchy,
			renderers = target.Renderers.Select(CaptureRenderer).ToArray(),
			materials = target.Materials.Select(CaptureMaterial).ToArray()
		};
	}

	private static RendererState CaptureRenderer(RendererTarget target)
	{
		//IL_00f6: Unknown result type (might be due to invalid IL or missing references)
		//IL_0100: Expected I4, but got Unknown
		//IL_0125: Unknown result type (might be due to invalid IL or missing references)
		Renderer renderer = target.Renderer;
		MaterialEditorCharaController controller = target.Wearable.Character.Controller;
		GameObject root = target.Wearable.Root;
		RendererPropertyState[] properties = (from RendererProperties property in Enum.GetValues(typeof(RendererProperties))
			select CaptureRendererProperty(controller, target.Wearable, renderer, root, property)).ToArray();
		return new RendererState
		{
			rendererId = target.Id,
			name = NormalizeName(((Object)renderer).name),
			path = target.Path,
			region = target.Region,
			rendererType = ((object)renderer).GetType().Name,
			enabled = renderer.enabled,
			gameObjectActiveSelf = ((Component)renderer).gameObject.activeSelf,
			activeInHierarchy = ((Component)renderer).gameObject.activeInHierarchy,
			shadowCastingMode = (int)renderer.shadowCastingMode,
			receiveShadows = renderer.receiveShadows,
			updateWhenOffscreen = (renderer is SkinnedMeshRenderer && ((SkinnedMeshRenderer)renderer).updateWhenOffscreen),
			meshVertices = (((Object)(object)GetMesh(renderer) == (Object)null) ? (-1) : GetMesh(renderer).vertexCount),
			meshSubmeshes = (((Object)(object)GetMesh(renderer) == (Object)null) ? (-1) : GetMesh(renderer).subMeshCount),
			bindings = target.Bindings.Select((BindingTarget binding) => new BindingState
			{
				materialSlot = binding.MaterialSlot,
				materialName = NormalizeName(((Object)binding.Material).name),
				shader = (((Object)(object)binding.Material.shader == (Object)null) ? string.Empty : ((Object)binding.Material.shader).name),
				renderQueue = binding.Material.renderQueue
			}).ToArray(),
			properties = properties
		};
	}

	private unsafe static RendererPropertyState CaptureRendererProperty(MaterialEditorCharaController controller, WearableTarget wearable, Renderer renderer, GameObject root, RendererProperties property)
	{
		//IL_0008: Unknown result type (might be due to invalid IL or missing references)
		//IL_000e: Unknown result type (might be due to invalid IL or missing references)
		//IL_001f: Unknown result type (might be due to invalid IL or missing references)
		//IL_0025: Unknown result type (might be due to invalid IL or missing references)
		//IL_0048: Unknown result type (might be due to invalid IL or missing references)
		string rendererPropertyValue = controller.GetRendererPropertyValue(wearable.Slot, wearable.ObjectType, renderer, property, root);
		string rendererPropertyValueOriginal = controller.GetRendererPropertyValueOriginal(wearable.Slot, wearable.ObjectType, renderer, property, root);
		return new RendererPropertyState
		{
			name = property.ToString(),
			current = CurrentRendererValue(renderer, property).ToString(CultureInfo.InvariantCulture),
			meOverride = (rendererPropertyValue ?? string.Empty),
			original = (rendererPropertyValueOriginal ?? string.Empty),
			overridePresent = !string.IsNullOrEmpty(rendererPropertyValue)
		};
	}

	private static int CurrentRendererValue(Renderer renderer, RendererProperties property)
	{
		//IL_0000: Unknown result type (might be due to invalid IL or missing references)
		//IL_001a: Expected I4, but got Unknown
		//IL_0027: Unknown result type (might be due to invalid IL or missing references)
		//IL_002d: Expected I4, but got Unknown
		//IL_0040: Unknown result type (might be due to invalid IL or missing references)
		switch ((int)property)
		{
		case 0:
			return renderer.enabled ? 1 : 0;
		case 1:
			return (int)renderer.shadowCastingMode;
		case 2:
			return renderer.receiveShadows ? 1 : 0;
		case 4:
			if (!(renderer is SkinnedMeshRenderer) || !((SkinnedMeshRenderer)renderer).updateWhenOffscreen)
			{
				return 0;
			}
			return 1;
		case 3:
			return 0;
		default:
			return 0;
		}
	}

	private static MaterialState CaptureMaterial(MaterialTarget target)
	{
		//IL_0042: Unknown result type (might be due to invalid IL or missing references)
		//IL_005c: Unknown result type (might be due to invalid IL or missing references)
		//IL_0077: Unknown result type (might be due to invalid IL or missing references)
		//IL_0091: Unknown result type (might be due to invalid IL or missing references)
		Material primary = target.Primary;
		WearableTarget wearable = target.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		string shader = (((Object)(object)primary.shader == (Object)null) ? string.Empty : ((Object)primary.shader).name);
		string materialShader = controller.GetMaterialShader(wearable.Slot, wearable.ObjectType, primary, wearable.Root);
		string materialShaderOriginal = controller.GetMaterialShaderOriginal(wearable.Slot, wearable.ObjectType, primary, wearable.Root);
		int? materialShaderRenderQueue = controller.GetMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, primary, wearable.Root);
		int? materialShaderRenderQueueOriginal = controller.GetMaterialShaderRenderQueueOriginal(wearable.Slot, wearable.ObjectType, primary, wearable.Root);
		List<PropertyState> list = CaptureProperties(target);
		return new MaterialState
		{
			materialId = target.Id,
			name = target.Name,
			role = target.Role,
			primaryRendererId = (target.Bindings.FirstOrDefault((BindingTarget binding) => (Object)(object)binding.Material == (Object)(object)target.Primary)?.RendererTarget.Id ?? string.Empty),
			primaryRendererPath = (target.Bindings.FirstOrDefault((BindingTarget binding) => (Object)(object)binding.Material == (Object)(object)target.Primary)?.RendererTarget.Path ?? string.Empty),
			activeBindingCount = target.Bindings.Count((BindingTarget binding) => ((Component)binding.RendererTarget.Renderer).gameObject.activeInHierarchy),
			enabledBindingCount = target.Bindings.Count((BindingTarget binding) => binding.RendererTarget.Renderer.enabled),
			regions = target.Bindings.Select((BindingTarget binding) => binding.RendererTarget.Region).Distinct().OrderBy((string item) => item, StringComparer.Ordinal)
				.ToArray(),
			shader = shader,
			shaderMeOverride = (materialShader ?? string.Empty),
			shaderOriginal = (materialShaderOriginal ?? string.Empty),
			shaderOverridePresent = !string.IsNullOrEmpty(materialShader),
			renderQueue = primary.renderQueue,
			renderQueueMeOverride = (materialShaderRenderQueue.HasValue ? materialShaderRenderQueue.Value.ToString(CultureInfo.InvariantCulture) : string.Empty),
			renderQueueOriginal = (materialShaderRenderQueueOriginal.HasValue ? materialShaderRenderQueueOriginal.Value.ToString(CultureInfo.InvariantCulture) : string.Empty),
			renderQueueOverridePresent = materialShaderRenderQueue.HasValue,
			heterogeneousBindings = (target.Bindings.Select((BindingTarget binding) => (!((Object)(object)binding.Material.shader == (Object)null)) ? ((Object)binding.Material.shader).name : string.Empty).Distinct().Count() > 1),
			bindings = target.Bindings.Select((BindingTarget binding) => new MaterialBindingState
			{
				rendererId = binding.RendererTarget.Id,
				rendererPath = binding.RendererTarget.Path,
				region = binding.RendererTarget.Region,
				rendererEnabled = binding.RendererTarget.Renderer.enabled,
				activeInHierarchy = ((Component)binding.RendererTarget.Renderer).gameObject.activeInHierarchy,
				materialSlot = binding.MaterialSlot,
				shader = (((Object)(object)binding.Material.shader == (Object)null) ? string.Empty : ((Object)binding.Material.shader).name)
			}).ToArray(),
			properties = list.ToArray(),
			orphanOverrides = CaptureOrphanOverrides(target, list)
		};
	}

	private static List<PropertyState> CaptureProperties(MaterialTarget target)
	{
		//IL_00d5: Unknown result type (might be due to invalid IL or missing references)
		//IL_00da: Unknown result type (might be due to invalid IL or missing references)
		//IL_0102: Unknown result type (might be due to invalid IL or missing references)
		//IL_0105: Invalid comparison between Unknown and I4
		Material primary = target.Primary;
		string key = (((Object)(object)primary.shader == (Object)null) ? string.Empty : ((Object)primary.shader).name);
		if (!MaterialEditorPluginBase.XMLShaderProperties.TryGetValue(key, out var value) && !MaterialEditorPluginBase.XMLShaderProperties.TryGetValue("default", out value))
		{
			value = new Dictionary<string, ShaderPropertyData>();
		}
		List<PropertyState> list = new List<PropertyState>();
		foreach (KeyValuePair<string, ShaderPropertyData> item in value.OrderBy((KeyValuePair<string, ShaderPropertyData> item) => item.Value.Type).ThenBy((KeyValuePair<string, ShaderPropertyData> item) => item.Key, StringComparer.Ordinal))
		{
			string propertyName = item.Key;
			ShaderPropertyType type = item.Value.Type;
			if ((!((Object)(object)MaterialEditorPluginBase.Instance != (Object)null) || !MaterialEditorPluginBase.Instance.CheckBlacklist(target.Name, propertyName)) && ((int)type == 3 || target.Bindings.Any((BindingTarget binding) => binding.Material.HasProperty("_" + propertyName))))
			{
				list.Add(CaptureProperty(target, propertyName, item.Value));
			}
		}
		return list;
	}

	private static PropertyState CaptureProperty(MaterialTarget target, string propertyName, ShaderPropertyData data)
	{
		//IL_012f: Unknown result type (might be due to invalid IL or missing references)
		//IL_0135: Invalid comparison between Unknown and I4
		//IL_021c: Unknown result type (might be due to invalid IL or missing references)
		//IL_0222: Invalid comparison between Unknown and I4
		//IL_015a: Unknown result type (might be due to invalid IL or missing references)
		//IL_017b: Unknown result type (might be due to invalid IL or missing references)
		//IL_0309: Unknown result type (might be due to invalid IL or missing references)
		//IL_030f: Invalid comparison between Unknown and I4
		//IL_0238: Unknown result type (might be due to invalid IL or missing references)
		//IL_023d: Unknown result type (might be due to invalid IL or missing references)
		//IL_0247: Unknown result type (might be due to invalid IL or missing references)
		//IL_0268: Unknown result type (might be due to invalid IL or missing references)
		//IL_0283: Unknown result type (might be due to invalid IL or missing references)
		//IL_0411: Unknown result type (might be due to invalid IL or missing references)
		//IL_0334: Unknown result type (might be due to invalid IL or missing references)
		//IL_0355: Unknown result type (might be due to invalid IL or missing references)
		//IL_02a3: Unknown result type (might be due to invalid IL or missing references)
		//IL_043b: Unknown result type (might be due to invalid IL or missing references)
		//IL_0465: Unknown result type (might be due to invalid IL or missing references)
		//IL_046a: Unknown result type (might be due to invalid IL or missing references)
		//IL_047d: Unknown result type (might be due to invalid IL or missing references)
		//IL_0482: Unknown result type (might be due to invalid IL or missing references)
		//IL_048c: Unknown result type (might be due to invalid IL or missing references)
		//IL_04ad: Unknown result type (might be due to invalid IL or missing references)
		//IL_04ce: Unknown result type (might be due to invalid IL or missing references)
		//IL_04ef: Unknown result type (might be due to invalid IL or missing references)
		//IL_02c8: Unknown result type (might be due to invalid IL or missing references)
		//IL_05c0: Unknown result type (might be due to invalid IL or missing references)
		//IL_05e0: Unknown result type (might be due to invalid IL or missing references)
		//IL_0605: Unknown result type (might be due to invalid IL or missing references)
		//IL_0616: Unknown result type (might be due to invalid IL or missing references)
		//IL_0636: Unknown result type (might be due to invalid IL or missing references)
		//IL_065b: Unknown result type (might be due to invalid IL or missing references)
		WearableTarget wearable = target.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		Material val = target.Bindings.Select((BindingTarget binding) => binding.Material).FirstOrDefault((Material candidate) => (int)data.Type == 3 || candidate.HasProperty("_" + propertyName)) ?? target.Primary;
		PropertyState propertyState = new PropertyState
		{
			name = propertyName,
			type = data.Type.ToString(),
			manifestVisible = true,
			hasMin = data.MinValue.HasValue,
			min = data.MinValue.GetValueOrDefault(),
			hasMax = data.MaxValue.HasValue,
			max = data.MaxValue.GetValueOrDefault(),
			supportedBindings = target.Bindings.Count((BindingTarget binding) => (int)data.Type == 3 || binding.Material.HasProperty("_" + propertyName)),
			totalBindings = target.Bindings.Count
		};
		if ((int)data.Type == 2)
		{
			float value = val.GetFloat("_" + propertyName);
			float? materialFloatPropertyValue = controller.GetMaterialFloatPropertyValue(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			float? materialFloatPropertyValueOriginal = controller.GetMaterialFloatPropertyValueOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			propertyState.current = FormatFloat(value);
			propertyState.meOverride = (materialFloatPropertyValue.HasValue ? FormatFloat(materialFloatPropertyValue.Value) : string.Empty);
			propertyState.original = (materialFloatPropertyValueOriginal.HasValue ? FormatFloat(materialFloatPropertyValueOriginal.Value) : propertyState.current);
			propertyState.overridePresent = materialFloatPropertyValue.HasValue;
			propertyState.uniformAcrossBindings = Uniform(target, (BindingTarget binding) => (!binding.Material.HasProperty("_" + propertyName)) ? "<unsupported>" : FormatFloat(binding.Material.GetFloat("_" + propertyName)));
		}
		else if ((int)data.Type == 1)
		{
			Color color = val.GetColor("_" + propertyName);
			Color? materialColorPropertyValue = controller.GetMaterialColorPropertyValue(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			Color? materialColorPropertyValueOriginal = controller.GetMaterialColorPropertyValueOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			propertyState.current = FormatColor(color);
			propertyState.meOverride = (materialColorPropertyValue.HasValue ? FormatColor(materialColorPropertyValue.Value) : string.Empty);
			propertyState.original = (materialColorPropertyValueOriginal.HasValue ? FormatColor(materialColorPropertyValueOriginal.Value) : propertyState.current);
			propertyState.overridePresent = materialColorPropertyValue.HasValue;
			propertyState.uniformAcrossBindings = Uniform(target, (BindingTarget binding) => (!binding.Material.HasProperty("_" + propertyName)) ? "<unsupported>" : FormatColor(binding.Material.GetColor("_" + propertyName)));
		}
		else if ((int)data.Type == 3)
		{
			bool flag = val.IsKeywordEnabled("_" + propertyName);
			bool? materialKeywordPropertyValue = controller.GetMaterialKeywordPropertyValue(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			bool? materialKeywordPropertyValueOriginal = controller.GetMaterialKeywordPropertyValueOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			propertyState.current = (flag ? "true" : "false");
			propertyState.meOverride = ((!materialKeywordPropertyValue.HasValue) ? string.Empty : (materialKeywordPropertyValue.Value ? "true" : "false"));
			propertyState.original = ((!materialKeywordPropertyValueOriginal.HasValue) ? propertyState.current : (materialKeywordPropertyValueOriginal.Value ? "true" : "false"));
			propertyState.overridePresent = materialKeywordPropertyValue.HasValue;
			propertyState.uniformAcrossBindings = Uniform(target, (BindingTarget binding) => (!binding.Material.IsKeywordEnabled("_" + propertyName)) ? "false" : "true");
		}
		else if ((int)data.Type == 0)
		{
			Texture texture = val.GetTexture("_" + propertyName);
			bool materialTextureOriginal = controller.GetMaterialTextureOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			Vector2 textureOffset = val.GetTextureOffset("_" + propertyName);
			Vector2 textureScale = val.GetTextureScale("_" + propertyName);
			Vector2? materialTextureOffset = controller.GetMaterialTextureOffset(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			Vector2? materialTextureOffsetOriginal = controller.GetMaterialTextureOffsetOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			Vector2? materialTextureScale = controller.GetMaterialTextureScale(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			Vector2? materialTextureScaleOriginal = controller.GetMaterialTextureScaleOriginal(wearable.Slot, wearable.ObjectType, val, propertyName, wearable.Root);
			propertyState.current = TextureSummary(texture);
			propertyState.textureName = (((Object)(object)texture == (Object)null) ? string.Empty : NormalizeName(((Object)texture).name));
			propertyState.textureWidth = ((!((Object)(object)texture == (Object)null)) ? texture.width : 0);
			propertyState.textureHeight = ((!((Object)(object)texture == (Object)null)) ? texture.height : 0);
			propertyState.textureType = (((Object)(object)texture == (Object)null) ? string.Empty : ((object)texture).GetType().Name);
			propertyState.textureOverridePresent = !materialTextureOriginal;
			propertyState.overridePresent = !materialTextureOriginal || materialTextureOffset.HasValue || materialTextureScale.HasValue;
			propertyState.offset = FormatVector2(textureOffset);
			propertyState.offsetMeOverride = (materialTextureOffset.HasValue ? FormatVector2(materialTextureOffset.Value) : string.Empty);
			propertyState.offsetOriginal = (materialTextureOffsetOriginal.HasValue ? FormatVector2(materialTextureOffsetOriginal.Value) : propertyState.offset);
			propertyState.scale = FormatVector2(textureScale);
			propertyState.scaleMeOverride = (materialTextureScale.HasValue ? FormatVector2(materialTextureScale.Value) : string.Empty);
			propertyState.scaleOriginal = (materialTextureScaleOriginal.HasValue ? FormatVector2(materialTextureScaleOriginal.Value) : propertyState.scale);
			propertyState.textureOverrideSha256 = TryGetTextureOverrideSha256(controller, wearable, target.Name, propertyName);
			propertyState.uniformAcrossBindings = Uniform(target, (BindingTarget binding) => (!binding.Material.HasProperty("_" + propertyName)) ? "<unsupported>" : TextureSummary(binding.Material.GetTexture("_" + propertyName)));
		}
		return propertyState;
	}

	private static bool Uniform(MaterialTarget target, Func<BindingTarget, string> selector)
	{
		return target.Bindings.Select(selector).Distinct(StringComparer.Ordinal).Count() <= 1;
	}

	private static OrphanOverrideState[] CaptureOrphanOverrides(MaterialTarget target, List<PropertyState> visible)
	{
		HashSet<string> visible2 = new HashSet<string>(visible.Select((PropertyState item) => item.type + "|" + item.name), StringComparer.Ordinal);
		List<OrphanOverrideState> list = new List<OrphanOverrideState>();
		AddOrphans(target, "MaterialFloatPropertyList", "Float", visible2, list);
		AddOrphans(target, "MaterialColorPropertyList", "Color", visible2, list);
		AddOrphans(target, "MaterialKeywordPropertyList", "Keyword", visible2, list);
		AddOrphans(target, "MaterialTexturePropertyList", "Texture", visible2, list);
		return list.ToArray();
	}

	private static void AddOrphans(MaterialTarget target, string fieldName, string typeName, HashSet<string> visible, List<OrphanOverrideState> result)
	{
		FieldInfo field = typeof(MaterialEditorCharaController).GetField(fieldName, BindingFlags.Instance | BindingFlags.NonPublic);
		IEnumerable enumerable = ((field == null) ? null : (field.GetValue(target.Wearable.Character.Controller) as IEnumerable));
		if (enumerable == null)
		{
			return;
		}
		foreach (object item in enumerable)
		{
			if (OverrideMatches(item, target))
			{
				string text = Convert.ToString(GetPublicField(item, "Property"), CultureInfo.InvariantCulture);
				if (!visible.Contains(typeName + "|" + text))
				{
					result.Add(new OrphanOverrideState
					{
						type = typeName,
						name = text,
						value = FieldValueText(GetPublicField(item, (typeName == "Texture") ? "TexID" : "Value")),
						original = FieldValueText(GetPublicField(item, "ValueOriginal")),
						reason = "Stored by MaterialEditor but not visible in the current shader manifest."
					});
				}
			}
		}
	}

	private static bool OverrideMatches(object item, MaterialTarget target)
	{
		if (item == null)
		{
			return false;
		}
		object publicField = GetPublicField(item, "ObjectType");
		object publicField2 = GetPublicField(item, "Slot");
		object publicField3 = GetPublicField(item, "CoordinateIndex");
		object publicField4 = GetPublicField(item, "MaterialName");
		int num = CoordinateIndexForObject(target.Wearable);
		if (publicField != null && publicField.ToString() == target.Wearable.ObjectTypeName && Convert.ToInt32(publicField2, CultureInfo.InvariantCulture) == target.Wearable.Slot && Convert.ToInt32(publicField3, CultureInfo.InvariantCulture) == num)
		{
			return string.Equals(Convert.ToString(publicField4, CultureInfo.InvariantCulture), target.Name, StringComparison.Ordinal);
		}
		return false;
	}

	private static object GetPublicField(object item, string name)
	{
		return item?.GetType().GetField(name, BindingFlags.Instance | BindingFlags.Public)?.GetValue(item);
	}

	private static string FieldValueText(object value)
	{
		//IL_0012: Unknown result type (might be due to invalid IL or missing references)
		if (value == null)
		{
			return string.Empty;
		}
		if (value is Color)
		{
			return FormatColor((Color)value);
		}
		return Convert.ToString(value, CultureInfo.InvariantCulture);
	}

	private static string TryGetTextureOverrideSha256(MaterialEditorCharaController controller, WearableTarget wearable, string materialName, string propertyName)
	{
		byte[] array = TryGetTextureOverrideBytes(controller, wearable, materialName, propertyName);
		if (array != null)
		{
			return Sha256Bytes(array);
		}
		return string.Empty;
	}

	private static byte[] TryGetTextureOverrideBytes(MaterialEditorCharaController controller, WearableTarget wearable, string materialName, string propertyName)
	{
		FieldInfo field = typeof(MaterialEditorCharaController).GetField("MaterialTexturePropertyList", BindingFlags.Instance | BindingFlags.NonPublic);
		FieldInfo field2 = typeof(MaterialEditorCharaController).GetField("TextureDictionary", BindingFlags.Instance | BindingFlags.NonPublic);
		IEnumerable enumerable = ((field == null) ? null : (field.GetValue(controller) as IEnumerable));
		IDictionary dictionary = ((field2 == null) ? null : (field2.GetValue(controller) as IDictionary));
		if (enumerable == null || dictionary == null)
		{
			return null;
		}
		int num = CoordinateIndexForObject(wearable);
		foreach (object item in enumerable)
		{
			if (item != null && !(Convert.ToString(GetPublicField(item, "ObjectType"), CultureInfo.InvariantCulture) != wearable.ObjectTypeName) && Convert.ToInt32(GetPublicField(item, "CoordinateIndex"), CultureInfo.InvariantCulture) == num && Convert.ToInt32(GetPublicField(item, "Slot"), CultureInfo.InvariantCulture) == wearable.Slot && !(Convert.ToString(GetPublicField(item, "MaterialName"), CultureInfo.InvariantCulture) != materialName) && !(Convert.ToString(GetPublicField(item, "Property"), CultureInfo.InvariantCulture) != propertyName))
			{
				object publicField = GetPublicField(item, "TexID");
				if (publicField == null)
				{
					return null;
				}
				int num2 = Convert.ToInt32(publicField, CultureInfo.InvariantCulture);
				object obj = dictionary[num2];
				if (obj == null)
				{
					return null;
				}
				PropertyInfo property = obj.GetType().GetProperty("Data", BindingFlags.Instance | BindingFlags.Public);
				byte[] array = ((property == null) ? null : (property.GetValue(obj, null) as byte[]));
				return (array == null) ? null : ((byte[])array.Clone());
			}
		}
		return null;
	}

	private SelectionState ResolveSelection(RuntimeModel model, RuntimeCommand command, string plannedAction)
	{
		bool flag = plannedAction == "set-renderer" || plannedAction == "reset-renderer";
		string[] crossRegionTargetIds = new string[0];
		List<string> list;
		if (flag)
		{
			list = (from target in FilterRenderers(model, command)
				select target.Id).OrderBy((string id) => id, StringComparer.Ordinal).ToList();
		}
		else
		{
			List<MaterialTarget> source = (from target in FilterMaterials(model, command)
				where SupportsPlannedAction(target, command, plannedAction)
				select target).OrderBy((MaterialTarget target) => target.Id, StringComparer.Ordinal).ToList();
			list = source.Select((MaterialTarget target) => target.Id).ToList();
			if (!string.IsNullOrEmpty(command.regionPattern))
			{
				crossRegionTargetIds = (from target in source
					where target.Bindings.Select((BindingTarget binding) => binding.RendererTarget.Region).Distinct().Count() > 1
					select target.Id).ToArray();
			}
		}
		if (list.Count > 256)
		{
			throw new InvalidOperationException("Selection exceeds the safe batch limit of " + 256 + ".");
		}
		string value = model.InventoryId + "|" + plannedAction + "|" + (command.propertyType ?? string.Empty) + "|" + (command.propertyName ?? string.Empty) + "|" + string.Join("|", list.ToArray());
		return new SelectionState
		{
			plannedAction = plannedAction,
			targetDomain = (flag ? "renderer" : "material"),
			targetCount = list.Count,
			targetIds = list.ToArray(),
			requestedRegionPattern = (command.regionPattern ?? string.Empty),
			requestedMaterialRolePattern = (command.materialRolePattern ?? string.Empty),
			crossRegionTargetIds = crossRegionTargetIds,
			selectionDigest = "sel-" + Sha256Text(value).Substring(0, 24).ToLowerInvariant()
		};
	}

	private static IEnumerable<MaterialTarget> FilterMaterials(RuntimeModel model, RuntimeCommand command)
	{
		IEnumerable<MaterialTarget> enumerable = model.Materials;
		if (!string.IsNullOrEmpty(command.characterId))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Wearable.Character.Id == command.characterId);
		}
		if (!string.IsNullOrEmpty(command.objectType))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Wearable.ObjectTypeName == command.objectType);
		}
		if (command.slot >= 0)
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Wearable.Slot == command.slot);
		}
		if (!string.IsNullOrEmpty(command.objectId))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Wearable.Id == command.objectId);
		}
		if (!string.IsNullOrEmpty(command.materialId))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Id == command.materialId);
		}
		if (!string.IsNullOrEmpty(command.materialNamePattern))
		{
			enumerable = enumerable.Where((MaterialTarget target) => WildcardMatch(target.Name, command.materialNamePattern));
		}
		if (!string.IsNullOrEmpty(command.materialRolePattern))
		{
			enumerable = enumerable.Where((MaterialTarget target) => WildcardMatch(target.Role, command.materialRolePattern));
		}
		if (!string.IsNullOrEmpty(command.shaderNamePattern))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Bindings.Any((BindingTarget binding) => WildcardMatch(((Object)(object)binding.Material.shader == (Object)null) ? string.Empty : ((Object)binding.Material.shader).name, command.shaderNamePattern)));
		}
		if (!string.IsNullOrEmpty(command.regionPattern))
		{
			enumerable = enumerable.Where((MaterialTarget target) => target.Bindings.Any((BindingTarget binding) => WildcardMatch(binding.RendererTarget.Region, command.regionPattern)));
		}
		return enumerable;
	}

	private static IEnumerable<RendererTarget> FilterRenderers(RuntimeModel model, RuntimeCommand command)
	{
		IEnumerable<RendererTarget> enumerable = model.Renderers;
		if (!string.IsNullOrEmpty(command.characterId))
		{
			enumerable = enumerable.Where((RendererTarget target) => target.Wearable.Character.Id == command.characterId);
		}
		if (!string.IsNullOrEmpty(command.objectType))
		{
			enumerable = enumerable.Where((RendererTarget target) => target.Wearable.ObjectTypeName == command.objectType);
		}
		if (command.slot >= 0)
		{
			enumerable = enumerable.Where((RendererTarget target) => target.Wearable.Slot == command.slot);
		}
		if (!string.IsNullOrEmpty(command.objectId))
		{
			enumerable = enumerable.Where((RendererTarget target) => target.Wearable.Id == command.objectId);
		}
		if (!string.IsNullOrEmpty(command.rendererId))
		{
			enumerable = enumerable.Where((RendererTarget target) => target.Id == command.rendererId);
		}
		if (!string.IsNullOrEmpty(command.rendererNamePattern))
		{
			enumerable = enumerable.Where((RendererTarget target) => WildcardMatch(NormalizeName(((Object)target.Renderer).name), command.rendererNamePattern));
		}
		if (!string.IsNullOrEmpty(command.regionPattern))
		{
			enumerable = enumerable.Where((RendererTarget target) => WildcardMatch(target.Region, command.regionPattern));
		}
		return enumerable;
	}

	private static int CoordinateIndexForObject(WearableTarget target)
	{
		if (!(target.ObjectTypeName == "Clothing") && !(target.ObjectTypeName == "Accessory"))
		{
			return 0;
		}
		return target.Character.Controller.CurrentCoordinateIndex;
	}

	private static bool WildcardMatch(string value, string pattern)
	{
		if (string.IsNullOrEmpty(pattern) || pattern == "*")
		{
			return true;
		}
		value = value ?? string.Empty;
		int num = 0;
		int i = 0;
		int num2 = -1;
		int num3 = -1;
		while (num < value.Length)
		{
			if (i < pattern.Length && (pattern[i] == '?' || char.ToUpperInvariant(pattern[i]) == char.ToUpperInvariant(value[num])))
			{
				num++;
				i++;
				continue;
			}
			if (i < pattern.Length && pattern[i] == '*')
			{
				num2 = i++;
				num3 = num;
				continue;
			}
			if (num2 >= 0)
			{
				i = num2 + 1;
				num = ++num3;
				continue;
			}
			return false;
		}
		for (; i < pattern.Length && pattern[i] == '*'; i++)
		{
		}
		return i == pattern.Length;
	}

	private static bool SupportsPlannedAction(MaterialTarget target, RuntimeCommand command, string action)
	{
		//IL_009f: Unknown result type (might be due to invalid IL or missing references)
		//IL_00a5: Invalid comparison between Unknown and I4
		switch (action)
		{
		case "set-shader":
		case "set-render-queue":
			return true;
		case "reset-property":
			if (command.propertyType == "Shader" || command.propertyType == "RenderQueue")
			{
				return true;
			}
			break;
		}
		if (string.IsNullOrEmpty(command.propertyName))
		{
			throw new InvalidOperationException(action + " requires propertyName.");
		}
		if (action == "export-texture")
		{
			return TryGetPropertyDefinition(target, command.propertyName, out var textureDefinition) && (int)textureDefinition.Type == 0 && target.Bindings.All(binding => binding.Material.HasProperty("_" + command.propertyName));
		}
		if (TryGetPropertyDefinition(target, command.propertyName, out var definition) && ((int)definition.Type == 3 || target.Bindings.Any((BindingTarget binding) => binding.Material.HasProperty("_" + command.propertyName))))
		{
			return true;
		}
		if (action == "reset-property")
		{
			return HasStoredOverride(target, command.propertyName, command.propertyType);
		}
		return false;
	}

	private static bool HasStoredOverride(MaterialTarget target, string propertyName, string propertyType)
	{
		string name;
		switch (propertyType)
		{
		case "Float":
			name = "MaterialFloatPropertyList";
			break;
		case "Color":
			name = "MaterialColorPropertyList";
			break;
		case "Keyword":
			name = "MaterialKeywordPropertyList";
			break;
		case "Texture":
		case "TextureOffset":
		case "TextureScale":
			name = "MaterialTexturePropertyList";
			break;
		default:
			return false;
		}
		FieldInfo field = typeof(MaterialEditorCharaController).GetField(name, BindingFlags.Instance | BindingFlags.NonPublic);
		IEnumerable enumerable = ((field == null) ? null : (field.GetValue(target.Wearable.Character.Controller) as IEnumerable));
		if (enumerable == null)
		{
			return false;
		}
		foreach (object item in enumerable)
		{
			if (OverrideMatches(item, target) && string.Equals(Convert.ToString(GetPublicField(item, "Property"), CultureInfo.InvariantCulture), propertyName, StringComparison.Ordinal))
			{
				return true;
			}
		}
		return false;
	}

	private static bool TryGetPropertyDefinition(MaterialTarget target, string propertyName, out ShaderPropertyData definition)
	{
		string key = (((Object)(object)target.Primary.shader == (Object)null) ? string.Empty : ((Object)target.Primary.shader).name);
		if (!MaterialEditorPluginBase.XMLShaderProperties.TryGetValue(key, out var value) && !MaterialEditorPluginBase.XMLShaderProperties.TryGetValue("default", out value))
		{
			definition = null;
			return false;
		}
		return value.TryGetValue(propertyName, out definition);
	}

	private static void RequireInventory(RuntimeCommand command, RuntimeModel model)
	{
		if (string.IsNullOrEmpty(command.expectedInventoryId) || command.expectedInventoryId != model.InventoryId)
		{
			throw new InvalidOperationException("expectedInventoryId does not match the current MaterialEditor object structure. Run inventory/resolve again.");
		}
	}

	private static void ValidateSelectionCommit(RuntimeCommand command, SelectionState selection)
	{
		if (selection.targetCount <= 0)
		{
			throw new InvalidOperationException("Selection matched no targets.");
		}
		if (command.expectedTargetCount != selection.targetCount)
		{
			throw new InvalidOperationException("expectedTargetCount mismatch. Expected " + command.expectedTargetCount + ", resolved " + selection.targetCount + ".");
		}
		if (string.IsNullOrEmpty(command.expectedSelectionDigest) || command.expectedSelectionDigest != selection.selectionDigest)
		{
			throw new InvalidOperationException("expectedSelectionDigest mismatch. Resolve the selection again before applying.");
		}
		if (selection.crossRegionTargetIds.Length != 0 && !command.allowCrossRegionBindings)
		{
			throw new InvalidOperationException("The region filter selected one or more MaterialEditor material keys shared by multiple character regions. Resolve by exact materialId or set allowCrossRegionBindings=true after reviewing crossRegionTargetIds.");
		}
	}

	private MutationState ApplyMakerBodyRenderMutation(RuntimeModel model, RuntimeCommand command, out string presetPath, out string presetSha256)
	{
		CharacterTarget characterTarget = RequireCharacter(model, command.characterId);
		RequireMakerBodyRenderDigest(command, characterTarget);
		MakerBodyRenderState before = CaptureMakerBodyRenderState(characterTarget);
		ChaFileBody body = characterTarget.Character.chaFile.custom.body;
		bool setMain = command.setSkinMainColor;
		bool setSub = command.setSkinSubColor;
		bool setGloss = command.setSkinGlossPower;
		Color main = body.skinMainColor;
		Color sub = body.skinSubColor;
		float gloss = body.skinGlossPower;
		presetPath = string.Empty;
		presetSha256 = string.Empty;
		if (command.action == "maker-body-render-load-preset")
		{
			MakerBodyRenderPreset preset = LoadMakerBodyRenderPreset(command, out presetPath, out presetSha256);
			setMain = true;
			setSub = true;
			setGloss = true;
			main = ColorFromArray(preset.skinMainColor, "skinMainColor");
			sub = ColorFromArray(preset.skinSubColor, "skinSubColor");
			gloss = preset.skinGlossPower;
		}
		else
		{
			if (setMain)
			{
				main = new Color(command.skinMainR, command.skinMainG, command.skinMainB, command.skinMainA);
			}
			if (setSub)
			{
				sub = new Color(command.skinSubR, command.skinSubG, command.skinSubB, command.skinSubA);
			}
			if (setGloss)
			{
				gloss = command.skinGlossPower;
			}
		}
		Transaction transaction = new Transaction
		{
			Id = "txn-" + DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ") + "-" + System.Guid.NewGuid().ToString("N").Substring(0, 8),
			InventoryId = model.InventoryId,
			Action = command.action,
			CreatedUtc = DateTime.UtcNow.ToString("O")
		};
		transaction.Undo.Add(new UndoEntry
		{
			Kind = "MakerBodyRender",
			Character = characterTarget.Character,
			RestoreSkinMainColor = setMain,
			RestoreSkinSubColor = setSub,
			RestoreSkinGlossPower = setGloss,
			PreviousSkinMainColor = body.skinMainColor,
			PreviousSkinSubColor = body.skinSubColor,
			PreviousSkinGlossPower = body.skinGlossPower
		});
		try
		{
			ApplyMakerBodyRenderValues(characterTarget.Character, setMain, main, setSub, sub, setGloss, gloss);
		}
		catch
		{
			RollbackTransaction(transaction);
			throw;
		}
		CommitTransaction(transaction, model.InventoryId);
		MakerBodyRenderState after = CaptureMakerBodyRenderState(characterTarget);
		List<string> changedFields = new List<string>();
		if (setMain) changedFields.Add("skinMainColor");
		if (setSub) changedFields.Add("skinSubColor");
		if (setGloss) changedFields.Add("skinGlossPower");
		return new MutationState
		{
			transactionId = transaction.Id,
			action = transaction.Action,
			targetCount = 1,
			status = "APPLIED_IN_MEMORY_MAKER_BODY_RENDER",
			canPersistOnlyIfUserSaves = true,
			domain = "MakerBuiltInBodyRendering",
			changedFields = changedFields.ToArray(),
			beforeMakerBodyRender = before,
			afterMakerBodyRender = after
		};
	}

	private static void ApplyMakerBodyRenderValues(ChaControl character, bool setMain, Color main, bool setSub, Color sub, bool setGloss, float gloss)
	{
		ChaFileBody body = character.chaFile.custom.body;
		if (setMain)
		{
			body.skinMainColor = main;
		}
		if (setSub)
		{
			body.skinSubColor = sub;
		}
		if (setMain || setSub)
		{
			character.AddUpdateCMFaceColorFlags(setMain, setSub, false, false, false, false, false);
			character.CreateFaceTexture();
			character.SetFaceBaseMaterial();
			character.AddUpdateCMBodyColorFlags(setMain, setSub, false, false, false, false);
			character.CreateBodyTexture();
			character.SetBodyBaseMaterial();
		}
		if (setGloss)
		{
			body.skinGlossPower = gloss;
			character.ChangeSettingSkinGlossPower();
		}
	}

	private static void RequireMakerBodyRenderDigest(RuntimeCommand command, CharacterTarget target)
	{
		MakerBodyRenderState state = CaptureMakerBodyRenderState(target);
		if (command.expectedMakerBodyRenderDigest != state.stateDigest)
		{
			throw new InvalidOperationException("expectedMakerBodyRenderDigest does not match current Maker body-render state. Run maker-body-render-get or inventory again.");
		}
	}

	private MutationState ApplyMakerNativeAnatomyMutation(RuntimeModel model, RuntimeCommand command, out string presetPath, out string presetSha256)
	{
		CharacterTarget target = RequireCharacter(model, command.characterId);
		RequireNativeAnatomyDigest(command, target);
		MakerNativeAnatomyState before = CaptureMakerNativeAnatomyState(target);
		MakerNativeBodyState nativeBody = null;
		AbmxBoneState[] abmxResidual = new AbmxBoneState[0];
		bool shapeOnly = false;
		presetPath = string.Empty;
		presetSha256 = string.Empty;
		if (command.action == "maker-anatomy-load-preset")
		{
			MakerNativeAnatomyPreset preset = LoadMakerNativeAnatomyPreset(command, out presetPath, out presetSha256);
			nativeBody = preset.nativeBody;
			abmxResidual = preset.abmxResidual ?? new AbmxBoneState[0];
		}
		else if (command.action == "maker-anatomy-load-legacy-body-preset")
		{
			LegacyMakerBodyPreset preset2 = LoadLegacyMakerBodyPreset(command, out presetPath, out presetSha256);
			nativeBody = CloneNativeBodyState(before.nativeBody);
			nativeBody.shapeValueBodyNames = NativeBodyShapeNames.ToArray();
			nativeBody.shapeValueBody = preset2.body.ToArray();
			shapeOnly = true;
		}
		else
		{
			nativeBody = command.nativeAnatomy.nativeBody;
			abmxResidual = command.nativeAnatomy.abmxResidual ?? new AbmxBoneState[0];
		}
		if (nativeBody != null) ValidateNativeBodyStateAgainstBaseline(nativeBody, before.nativeBody);
		ValidateAbmxResidual(abmxResidual);
		Transaction transaction = new Transaction
		{
			Id = "txn-" + DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ") + "-" + System.Guid.NewGuid().ToString("N").Substring(0, 8),
			InventoryId = model.InventoryId,
			Action = command.action,
			CreatedUtc = DateTime.UtcNow.ToString("O")
		};
		transaction.Undo.Add(new UndoEntry
		{
			Kind = "MakerNativeAnatomy",
			Character = target.Character,
			PreviousNativeAnatomy = before,
			NativeAnatomyTouchedAbmxBones = abmxResidual.Select((AbmxBoneState item) => item.boneName).ToArray()
		});
		try
		{
			if (nativeBody != null)
			{
				if (shapeOnly)
				{
					ApplyNativeBodyShapeState(target.Character, nativeBody);
				}
				else
				{
					ApplyNativeBodyState(target.Character, nativeBody);
				}
			}
			if (abmxResidual.Length > 0)
			{
				ApplyAbmxResidual(target.Character, abmxResidual);
			}
			BoneController boneController = ((Component)target.Character).GetComponent<BoneController>();
			if ((Object)(object)boneController != (Object)null && nativeBody != null)
			{
				boneController.NeedsBaselineUpdate = true;
			}
		}
		catch
		{
			RollbackTransaction(transaction);
			throw;
		}
		CommitTransaction(transaction, model.InventoryId);
		MakerNativeAnatomyState after = CaptureMakerNativeAnatomyState(target);
		List<string> changed = new List<string>();
		if (nativeBody != null) changed.Add(shapeOnly ? "nativeBody.shapeValueBody" : "nativeBody");
		if (abmxResidual.Length > 0) changed.Add("abmxResidual");
		return new MutationState
		{
			transactionId = transaction.Id,
			action = transaction.Action,
			targetCount = 1,
			status = "APPLIED_IN_MEMORY_MAKER_NATIVE_ANATOMY",
			canPersistOnlyIfUserSaves = true,
			domain = "MakerNativeBodyAndABMXResidual",
			changedFields = changed.ToArray(),
			beforeMakerNativeAnatomy = before,
			afterMakerNativeAnatomy = after
		};
	}

	private static void RequireNativeAnatomyDigest(RuntimeCommand command, CharacterTarget target)
	{
		MakerNativeAnatomyState state = CaptureMakerNativeAnatomyState(target);
		if (command.expectedNativeAnatomyDigest != state.stateDigest)
		{
			throw new InvalidOperationException("expectedNativeAnatomyDigest does not match current native anatomy state. Run maker-anatomy-get or inventory again.");
		}
	}

	private static void ApplyNativeBodyState(ChaControl character, MakerNativeBodyState state)
	{
		ValidateNativeBodyStateStructure(state);
		ChaFileBody body = character.chaFile.custom.body;
		body.shapeValueBody = state.shapeValueBody.ToArray();
		body.bustSoftness = state.bustSoftness;
		body.bustWeight = state.bustWeight;
		body.typeBone = state.typeBone;
		body.skinId = state.skinId;
		body.detailId = state.detailId;
		body.detailPower = state.detailPower;
		body.skinMainColor = ColorFromNativeArray(state.skinMainColor, "nativeBody.skinMainColor");
		body.skinSubColor = ColorFromNativeArray(state.skinSubColor, "nativeBody.skinSubColor");
		body.skinGlossPower = state.skinGlossPower;
		body.paintId = state.paintId.ToArray();
		body.paintColor = ColorsFromFlat(state.paintColor, "nativeBody.paintColor");
		body.paintLayoutId = state.paintLayoutId.ToArray();
		body.paintLayout = VectorsFromFlat(state.paintLayout, "nativeBody.paintLayout");
		body.sunburnId = state.sunburnId;
		body.sunburnColor = ColorFromNativeArray(state.sunburnColor, "nativeBody.sunburnColor");
		body.nipId = state.nipId;
		body.nipColor = ColorFromNativeArray(state.nipColor, "nativeBody.nipColor");
		body.nipGlossPower = state.nipGlossPower;
		body.areolaSize = state.areolaSize;
		body.underhairId = state.underhairId;
		body.underhairColor = ColorFromNativeArray(state.underhairColor, "nativeBody.underhairColor");
		body.nailColor = ColorFromNativeArray(state.nailColor, "nativeBody.nailColor");
		body.nailGlossPower = state.nailGlossPower;
		body.drawAddLine = state.drawAddLine;
		character.UpdateShapeBodyValueFromCustomInfo();
		character.UpdateBustSoftnessAndGravity();
		character.updateShape = true;
		character.AddUpdateCMFaceColorFlags(true, true, false, false, false, false, false);
		character.CreateFaceTexture();
		character.SetFaceBaseMaterial();
		character.AddUpdateCMBodyTexFlags(true, true, true, true, true);
		character.AddUpdateCMBodyColorFlags(true, true, true, true, true, true);
		character.CreateBodyTexture();
		character.SetBodyBaseMaterial();
		character.ChangeCustomBodyWithoutCustomTexture();
	}

	private static void ApplyNativeBodyShapeState(ChaControl character, MakerNativeBodyState state)
	{
		ValidateNativeBodyStateStructure(state);
		character.chaFile.custom.body.shapeValueBody = state.shapeValueBody.ToArray();
		character.UpdateShapeBodyValueFromCustomInfo();
		character.UpdateBustSoftnessAndGravity();
		character.updateShape = true;
	}

	private static Color[] ColorsFromFlat(float[] values, string label)
	{
		ValidateFiniteArrayExact(values, 8, label);
		return new Color[2]
		{
			new Color(values[0], values[1], values[2], values[3]),
			new Color(values[4], values[5], values[6], values[7])
		};
	}

	private static Vector4[] VectorsFromFlat(float[] values, string label)
	{
		ValidateFiniteArrayExact(values, 8, label);
		return new Vector4[2]
		{
			new Vector4(values[0], values[1], values[2], values[3]),
			new Vector4(values[4], values[5], values[6], values[7])
		};
	}

	private static Color ColorFromNativeArray(float[] values, string label)
	{
		ValidateFiniteArrayExact(values, 4, label);
		return new Color(values[0], values[1], values[2], values[3]);
	}

	private static void ApplyAbmxResidual(ChaControl character, AbmxBoneState[] residual)
	{
		ValidateAbmxResidual(residual);
		BoneController controller = ((Component)character).GetComponent<BoneController>();
		if ((Object)(object)controller == (Object)null)
		{
			throw new InvalidOperationException("KKABMX 4.4.6.3 BoneController is not attached to the active character.");
		}
		foreach (AbmxBoneState state in residual)
		{
			if (!IsSafeBodyBone(character, state.boneName))
			{
				throw new InvalidOperationException("ABMX bone is not inside the body hierarchy or belongs to the head/accessory domain: " + state.boneName);
			}
			BoneModifier modifier = controller.GetModifier(state.boneName);
			if (modifier != null && modifier.IsCoordinateSpecific())
			{
				throw new InvalidOperationException("Refusing to collapse existing coordinate-specific ABMX data for bone: " + state.boneName);
			}
			if (modifier == null)
			{
				modifier = new BoneModifier(state.boneName);
				controller.AddModifier(modifier);
			}
			modifier.MakeNonCoordinateSpecific();
			BoneModifierData data = modifier.CoordinateModifiers[0];
			data.ScaleModifier = new Vector3(state.scale[0], state.scale[1], state.scale[2]);
			data.LengthModifier = state.length;
			data.PositionModifier = new Vector3(state.position[0], state.position[1], state.position[2]);
			data.RotationModifier = new Vector3(state.rotation[0], state.rotation[1], state.rotation[2]);
		}
		controller.NeedsFullRefresh = true;
	}

	private static bool IsSafeBodyBone(ChaControl character, string boneName)
	{
		if (string.IsNullOrEmpty(boneName) || boneName.StartsWith("cf_pv_", StringComparison.Ordinal) || boneName.StartsWith("ca_", StringComparison.Ordinal))
		{
			return false;
		}
		Transform bodyTop = FindTransformRecursive(((Component)character).transform, "BodyTop");
		if ((Object)(object)bodyTop == (Object)null)
		{
			return false;
		}
		Transform bone = FindTransformRecursive(bodyTop, boneName);
		if ((Object)(object)bone == (Object)null)
		{
			return false;
		}
		Transform head = FindTransformRecursive(bodyTop, "cf_j_head");
		return (Object)(object)head == (Object)null || ((Object)(object)bone != (Object)(object)head && !bone.IsChildOf(head));
	}

	private static Transform FindTransformRecursive(Transform root, string name)
	{
		if ((Object)(object)root == (Object)null)
		{
			return null;
		}
		if (((Object)root).name == name)
		{
			return root;
		}
		for (int i = 0; i < root.childCount; i++)
		{
			Transform found = FindTransformRecursive(root.GetChild(i), name);
			if ((Object)(object)found != (Object)null) return found;
		}
		return null;
	}

	private static void HydrateNativeAnatomyCommand(RuntimeCommand command, string commandJson)
	{
		if (command == null || command.action != "maker-anatomy-set")
		{
			return;
		}
		if (!TryExtractJsonObjectProperty(commandJson, "nativeAnatomy", out string anatomyJson))
		{
			return;
		}
		if (command.nativeAnatomy == null)
		{
			command.nativeAnatomy = new MakerNativeAnatomyState();
		}
		HydrateNativeAnatomyState(command.nativeAnatomy, anatomyJson);
	}

	private static void HydrateNativeAnatomyPreset(MakerNativeAnatomyPreset preset, string presetJson)
	{
		if (preset == null)
		{
			return;
		}
		if (TryExtractJsonObjectProperty(presetJson, "nativeBody", out string bodyJson))
		{
			preset.nativeBody = JsonUtility.FromJson<MakerNativeBodyState>(bodyJson);
		}
		if (TryExtractJsonArrayProperty(presetJson, "abmxResidual", out string residualJson))
		{
			preset.abmxResidual = ParseAbmxResidualArray(residualJson);
		}
	}

	private static void HydrateNativeAnatomyState(MakerNativeAnatomyState state, string anatomyJson)
	{
		if (TryExtractJsonObjectProperty(anatomyJson, "nativeBody", out string bodyJson))
		{
			state.nativeBody = JsonUtility.FromJson<MakerNativeBodyState>(bodyJson);
		}
		if (TryExtractJsonArrayProperty(anatomyJson, "abmxResidual", out string residualJson))
		{
			state.abmxResidual = ParseAbmxResidualArray(residualJson);
		}
	}

	private static AbmxBoneState[] ParseAbmxResidualArray(string arrayJson)
	{
		if (string.IsNullOrEmpty(arrayJson) || arrayJson[0] != '[')
		{
			throw new InvalidOperationException("abmxResidual must be a JSON array.");
		}
		List<AbmxBoneState> residual = new List<AbmxBoneState>();
		int index = 1;
		while (index < arrayJson.Length)
		{
			while (index < arrayJson.Length && (char.IsWhiteSpace(arrayJson[index]) || arrayJson[index] == ','))
			{
				index++;
			}
			if (index >= arrayJson.Length || arrayJson[index] == ']')
			{
				break;
			}
			if (arrayJson[index] != '{')
			{
				throw new InvalidOperationException("abmxResidual contains a non-object item.");
			}
			int end = FindBalancedJsonValueEnd(arrayJson, index, '{', '}');
			if (end < index)
			{
				throw new InvalidOperationException("abmxResidual contains malformed JSON.");
			}
			AbmxBoneState state = JsonUtility.FromJson<AbmxBoneState>(arrayJson.Substring(index, end - index + 1));
			if (state == null)
			{
				throw new InvalidOperationException("abmxResidual contains an unreadable item.");
			}
			residual.Add(state);
			index = end + 1;
		}
		return residual.ToArray();
	}

	private static bool TryExtractJsonObjectProperty(string json, string propertyName, out string valueJson)
	{
		return TryExtractJsonProperty(json, propertyName, '{', '}', out valueJson);
	}

	private static bool TryExtractJsonArrayProperty(string json, string propertyName, out string valueJson)
	{
		return TryExtractJsonProperty(json, propertyName, '[', ']', out valueJson);
	}

	private static bool TryExtractJsonProperty(string json, string propertyName, char opening, char closing, out string valueJson)
	{
		valueJson = null;
		if (string.IsNullOrEmpty(json) || string.IsNullOrEmpty(propertyName))
		{
			return false;
		}
		string token = "\"" + propertyName + "\"";
		int searchIndex = 0;
		while (searchIndex < json.Length)
		{
			int propertyIndex = json.IndexOf(token, searchIndex, StringComparison.Ordinal);
			if (propertyIndex < 0)
			{
				return false;
			}
			int colonIndex = propertyIndex + token.Length;
			while (colonIndex < json.Length && char.IsWhiteSpace(json[colonIndex]))
			{
				colonIndex++;
			}
			if (colonIndex >= json.Length || json[colonIndex] != ':')
			{
				searchIndex = propertyIndex + token.Length;
				continue;
			}
			int valueIndex = colonIndex + 1;
			while (valueIndex < json.Length && char.IsWhiteSpace(json[valueIndex]))
			{
				valueIndex++;
			}
			if (valueIndex >= json.Length || json[valueIndex] != opening)
			{
				searchIndex = propertyIndex + token.Length;
				continue;
			}
			int end = FindBalancedJsonValueEnd(json, valueIndex, opening, closing);
			if (end < valueIndex)
			{
				return false;
			}
			valueJson = json.Substring(valueIndex, end - valueIndex + 1);
			return true;
		}
		return false;
	}

	private static int FindBalancedJsonValueEnd(string json, int start, char opening, char closing)
	{
		int depth = 0;
		bool inString = false;
		bool escaped = false;
		for (int i = start; i < json.Length; i++)
		{
			char value = json[i];
			if (inString)
			{
				if (escaped)
				{
					escaped = false;
				}
				else if (value == '\\')
				{
					escaped = true;
				}
				else if (value == '"')
				{
					inString = false;
				}
				continue;
			}
			if (value == '"')
			{
				inString = true;
			}
			else if (value == opening)
			{
				depth++;
			}
			else if (value == closing)
			{
				depth--;
				if (depth == 0)
				{
					return i;
				}
			}
		}
		return -1;
	}

	private MakerNativeAnatomyPreset LoadMakerNativeAnatomyPreset(RuntimeCommand command, out string path, out string sha256)
	{
		path = Path.Combine(_nativeAnatomyPresetRoot, command.presetName);
		ValidatePresetFile(path, command.presetSha256, "Maker native-anatomy preset", out sha256);
		string text = File.ReadAllText(path);
		MakerNativeAnatomyPreset preset = JsonUtility.FromJson<MakerNativeAnatomyPreset>(text);
		HydrateNativeAnatomyPreset(preset, text);
		ValidateMakerNativeAnatomyPreset(preset);
		return preset;
	}

	private LegacyMakerBodyPreset LoadLegacyMakerBodyPreset(RuntimeCommand command, out string path, out string sha256)
	{
		path = Path.Combine(_legacyBodyPresetRoot, command.presetName);
		ValidatePresetFile(path, command.presetSha256, "legacy KK Live body preset", out sha256);
		LegacyMakerBodyPreset preset = JsonUtility.FromJson<LegacyMakerBodyPreset>(File.ReadAllText(path));
		if (preset == null || preset.schema != "kkchara.body-preset.v1")
		{
			throw new InvalidOperationException("Legacy preset schema must be kkchara.body-preset.v1.");
		}
		if (preset.body == null || preset.body.Length != NativeBodyShapeNames.Length)
		{
			throw new InvalidOperationException("Legacy body preset must contain exactly " + NativeBodyShapeNames.Length + " values.");
		}
		if (preset.bodySliderNames == null || !preset.bodySliderNames.SequenceEqual(NativeBodyShapeNames))
		{
			throw new InvalidOperationException("Legacy body preset parameter order does not match the frozen original Maker order.");
		}
		ValidateUnitArray(preset.body, "legacy body preset");
		return preset;
	}

	private static void ValidatePresetFile(string path, string expectedSha256, string label, out string sha256)
	{
		if (!File.Exists(path)) throw new FileNotFoundException(label + " was not found.", path);
		sha256 = Sha256File(path);
		if (!string.IsNullOrEmpty(expectedSha256) && !string.Equals(expectedSha256, sha256, StringComparison.OrdinalIgnoreCase))
		{
			throw new InvalidOperationException("presetSha256 does not match the selected " + label + ".");
		}
	}

	private MutationState SaveMakerNativeAnatomyPreset(RuntimeCommand command, MakerNativeAnatomyState state, out string path, out string sha256)
	{
		path = Path.Combine(_nativeAnatomyPresetRoot, command.presetName);
		if (File.Exists(path)) throw new InvalidOperationException("Refusing to overwrite an existing Maker native-anatomy preset: " + path);
		MakerNativeAnatomyPreset preset = new MakerNativeAnatomyPreset
		{
			schema = "kkchara.native-anatomy-preset.v1",
			name = Path.GetFileNameWithoutExtension(command.presetName),
			nativeBody = state.nativeBody,
			abmxResidual = state.abmxResidual
		};
		ValidateMakerNativeAnatomyPreset(preset);
		File.WriteAllText(path, ResponseJson.Serialize(preset), new UTF8Encoding(false));
		sha256 = Sha256File(path);
		return new MutationState
		{
			transactionId = string.Empty,
			action = command.action,
			targetCount = 1,
			status = "SAVED_LOCAL_NATIVE_ANATOMY_PRESET_ONLY",
			canPersistOnlyIfUserSaves = true,
			domain = "LocalNativeAnatomyPreset",
			changedFields = new string[1] { "presetFile" },
			beforeMakerNativeAnatomy = state,
			afterMakerNativeAnatomy = state
		};
	}

	private static void ValidateMakerNativeAnatomyPreset(MakerNativeAnatomyPreset preset)
	{
		if (preset == null || preset.schema != "kkchara.native-anatomy-preset.v1")
		{
			throw new InvalidOperationException("Preset schema must be kkchara.native-anatomy-preset.v1.");
		}
		ValidateNativeBodyStateStructure(preset.nativeBody);
		ValidateAbmxResidual(preset.abmxResidual);
	}

	private static MakerNativeBodyState CloneNativeBodyState(MakerNativeBodyState source)
	{
		MakerNativeBodyState clone = JsonUtility.FromJson<MakerNativeBodyState>(JsonUtility.ToJson(source));
		ValidateNativeBodyStateStructure(clone);
		return clone;
	}

	private MakerBodyRenderPreset LoadMakerBodyRenderPreset(RuntimeCommand command, out string path, out string sha256)
	{
		path = Path.Combine(_bodyRenderPresetRoot, command.presetName);
		if (!File.Exists(path))
		{
			throw new FileNotFoundException("Maker body-render preset was not found.", path);
		}
		sha256 = Sha256File(path);
		if (!string.IsNullOrEmpty(command.presetSha256) && !string.Equals(command.presetSha256, sha256, StringComparison.OrdinalIgnoreCase))
		{
			throw new InvalidOperationException("presetSha256 does not match the selected Maker body-render preset.");
		}
		MakerBodyRenderPreset preset = JsonUtility.FromJson<MakerBodyRenderPreset>(File.ReadAllText(path));
		ValidateMakerBodyRenderPreset(preset);
		return preset;
	}

	private MutationState SaveMakerBodyRenderPreset(RuntimeCommand command, MakerBodyRenderState state, out string path, out string sha256)
	{
		path = Path.Combine(_bodyRenderPresetRoot, command.presetName);
		if (File.Exists(path))
		{
			throw new InvalidOperationException("Refusing to overwrite an existing Maker body-render preset: " + path);
		}
		MakerBodyRenderPreset preset = new MakerBodyRenderPreset
		{
			schema = "kkchara.maker-body-render-preset.v1",
			name = Path.GetFileNameWithoutExtension(command.presetName),
			skinMainColor = state.skinMainColor.ToArray(),
			skinSubColor = state.skinSubColor.ToArray(),
			skinGlossPower = state.skinGlossPower
		};
		string tempPath = path + ".tmp-" + System.Guid.NewGuid().ToString("N");
		try
		{
			File.WriteAllText(tempPath, ResponseJson.Serialize(preset), new UTF8Encoding(false));
			File.Move(tempPath, path);
		}
		finally
		{
			if (File.Exists(tempPath))
			{
				File.Delete(tempPath);
			}
		}
		sha256 = Sha256File(path);
		return new MutationState
		{
			action = command.action,
			targetCount = 1,
			status = "LOCAL_PRESET_WRITTEN_NO_RUNTIME_OR_CARD_CHANGE",
			canPersistOnlyIfUserSaves = false,
			domain = "MakerBuiltInBodyRendering",
			beforeMakerBodyRender = state,
			afterMakerBodyRender = state
		};
	}

	private static void ValidateMakerBodyRenderPreset(MakerBodyRenderPreset preset)
	{
		if (preset == null || preset.schema != "kkchara.maker-body-render-preset.v1")
		{
			throw new InvalidOperationException("Preset schema must be kkchara.maker-body-render-preset.v1.");
		}
		ValidateColorArray(preset.skinMainColor, "skinMainColor");
		ValidateColorArray(preset.skinSubColor, "skinSubColor");
		ValidateUnitFloat(preset.skinGlossPower, "skinGlossPower");
	}

	private static void ValidateColorArray(float[] value, string label)
	{
		if (value == null || value.Length != 4)
		{
			throw new InvalidOperationException(label + " must contain exactly four RGBA values.");
		}
		ValidateUnitColor(value[0], value[1], value[2], value[3], label);
	}

	private static void ValidateUnitColor(float r, float g, float b, float a, string label)
	{
		ValidateUnitFloat(r, label + ".r");
		ValidateUnitFloat(g, label + ".g");
		ValidateUnitFloat(b, label + ".b");
		ValidateUnitFloat(a, label + ".a");
	}

	private static void ValidateUnitFloat(float value, string label)
	{
		if (float.IsNaN(value) || float.IsInfinity(value) || value < 0f || value > 1f)
		{
			throw new InvalidOperationException(label + " must be finite and inside 0..1.");
		}
	}

	private static void ValidatePresetName(string value)
	{
		ValidateFileName(value);
		if (value.Length > 128 || !value.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
		{
			throw new InvalidOperationException("presetName must be a safe .json file name up to 128 characters.");
		}
	}

	private static void ValidateOptionalSha256(string value)
	{
		if (string.IsNullOrEmpty(value))
		{
			return;
		}
		if (value.Length != 64 || value.Any((char c) => !Uri.IsHexDigit(c)))
		{
			throw new InvalidOperationException("presetSha256 must be an exact 64-character hexadecimal SHA-256 or empty.");
		}
	}

	private void CommitTransaction(Transaction transaction, string inventoryId)
	{
		_history.Add(transaction);
		while (_history.Count > 20)
		{
			Transaction oldest = _history[0];
			_history.RemoveAt(0);
			DisposeTransaction(oldest);
		}
		_historyInventoryId = inventoryId;
	}

	private MutationState ApplyMutation(RuntimeModel model, RuntimeCommand command, SelectionState selection)
	{
		Transaction transaction = new Transaction
		{
			Id = "txn-" + DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ") + "-" + System.Guid.NewGuid().ToString("N").Substring(0, 8),
			InventoryId = model.InventoryId,
			Action = command.action,
			CreatedUtc = DateTime.UtcNow.ToString("O")
		};
		try
		{
			if (selection.targetDomain == "renderer")
			{
				Dictionary<string, RendererTarget> dictionary = model.Renderers.ToDictionary((RendererTarget target) => target.Id, StringComparer.Ordinal);
				string[] targetIds = selection.targetIds;
				foreach (string key in targetIds)
				{
					ApplyRendererMutation(dictionary[key], command, transaction);
				}
			}
			else
			{
				Dictionary<string, MaterialTarget> dictionary2 = model.Materials.ToDictionary((MaterialTarget target) => target.Id, StringComparer.Ordinal);
				string[] targetIds = selection.targetIds;
				foreach (string key2 in targetIds)
				{
					ApplyMaterialMutation(dictionary2[key2], command, transaction);
				}
			}
		}
		catch
		{
			RollbackTransaction(transaction);
			throw;
		}
		CommitTransaction(transaction, model.InventoryId);
		return new MutationState
		{
			transactionId = transaction.Id,
			action = transaction.Action,
			targetCount = transaction.Undo.Count,
			status = "APPLIED_IN_MEMORY_ME_OVERRIDE",
			canPersistOnlyIfUserSaves = true
		};
	}

	private void ApplyMaterialMutation(MaterialTarget target, RuntimeCommand command, Transaction transaction)
	{
		//IL_0147: Unknown result type (might be due to invalid IL or missing references)
		//IL_01b8: Unknown result type (might be due to invalid IL or missing references)
		//IL_01dd: Unknown result type (might be due to invalid IL or missing references)
		//IL_0211: Unknown result type (might be due to invalid IL or missing references)
		//IL_0267: Unknown result type (might be due to invalid IL or missing references)
		//IL_02c2: Unknown result type (might be due to invalid IL or missing references)
		//IL_02db: Unknown result type (might be due to invalid IL or missing references)
		//IL_032c: Unknown result type (might be due to invalid IL or missing references)
		//IL_0345: Unknown result type (might be due to invalid IL or missing references)
		//IL_041b: Unknown result type (might be due to invalid IL or missing references)
		//IL_03c6: Unknown result type (might be due to invalid IL or missing references)
		if (target.Bindings.Count == 0)
		{
			throw new InvalidOperationException("Material target has no bindings: " + target.Id);
		}
		ShaderPropertyData definition = null;
		if (command.action != "set-shader" && command.action != "set-render-queue" && (!(command.action == "reset-property") || (!(command.propertyType == "Shader") && !(command.propertyType == "RenderQueue"))))
		{
			if (!TryGetPropertyDefinition(target, command.propertyName, out definition))
			{
				if (command.action != "reset-property" || !HasStoredOverride(target, command.propertyName, command.propertyType))
				{
					throw new InvalidOperationException("Property is not declared by MaterialEditor and no stored override exists for target " + target.Id + ": " + command.propertyName);
				}
			}
			else
			{
				ValidatePropertyBindingCoverage(target, command, definition);
			}
		}
		UndoEntry item = CaptureMaterialUndo(target, command, definition);
		transaction.Undo.Add(item);
		MaterialEditorCharaController controller = target.Wearable.Character.Controller;
		WearableTarget wearable = target.Wearable;
		Material primary = target.Primary;
		if (command.action == "set-float")
		{
			RequireType(definition, (ShaderPropertyType)2, command);
			ValidateFloatValue(command.floatValue, definition);
			controller.SetMaterialFloatProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, command.floatValue, wearable.Root, true);
			ApplyFloatToBindings(target, command.propertyName, command.floatValue);
		}
		else if (command.action == "set-color")
		{
			RequireType(definition, (ShaderPropertyType)1, command);
			ValidateFinite(command.colorR, command.colorG, command.colorB, command.colorA);
			controller.SetMaterialColorProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, new Color(command.colorR, command.colorG, command.colorB, command.colorA), wearable.Root, true);
			ApplyColorToBindings(target, command.propertyName, new Color(command.colorR, command.colorG, command.colorB, command.colorA));
		}
		else if (command.action == "set-keyword")
		{
			RequireType(definition, (ShaderPropertyType)3, command);
			controller.SetMaterialKeywordProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, command.boolValue, wearable.Root, true);
			ApplyKeywordToBindings(target, command.propertyName, command.boolValue);
		}
		else if (command.action == "set-texture")
		{
			RequireType(definition, (ShaderPropertyType)0, command);
			string text = ValidateTexturePath(command.texturePath, command.textureSha256);
			controller.SetMaterialTextureFromFile(wearable.Slot, wearable.ObjectType, primary, command.propertyName, text, wearable.Root, false);
			ApplyTextureToBindings(target, command.propertyName, primary.GetTexture("_" + command.propertyName));
		}
		else if (command.action == "set-texture-offset")
		{
			RequireType(definition, (ShaderPropertyType)0, command);
			ValidateFinite(command.vectorX, command.vectorY);
			controller.SetMaterialTextureOffset(wearable.Slot, wearable.ObjectType, primary, command.propertyName, new Vector2(command.vectorX, command.vectorY), wearable.Root, true);
			ApplyTextureOffsetToBindings(target, command.propertyName, new Vector2(command.vectorX, command.vectorY));
		}
		else if (command.action == "set-texture-scale")
		{
			RequireType(definition, (ShaderPropertyType)0, command);
			ValidateFinite(command.vectorX, command.vectorY);
			controller.SetMaterialTextureScale(wearable.Slot, wearable.ObjectType, primary, command.propertyName, new Vector2(command.vectorX, command.vectorY), wearable.Root, true);
			ApplyTextureScaleToBindings(target, command.propertyName, new Vector2(command.vectorX, command.vectorY));
		}
		else if (command.action == "set-shader")
		{
			if (string.IsNullOrEmpty(command.stringValue))
			{
				throw new InvalidOperationException("set-shader requires stringValue.");
			}
			if (!MaterialEditorPluginBase.LoadedShaders.TryGetValue(command.stringValue, out var value) || value == null || (Object)(object)value.Shader == (Object)null)
			{
				throw new InvalidOperationException("Shader is not loaded by MaterialEditor: " + command.stringValue);
			}
			controller.SetMaterialShader(wearable.Slot, wearable.ObjectType, primary, command.stringValue, wearable.Root, true);
			ApplyShaderToBindings(target, value.Shader, value.RenderQueue);
		}
		else if (command.action == "set-render-queue")
		{
			if (command.intValue < -1 || command.intValue > 5000)
			{
				throw new InvalidOperationException("Render queue must be inside -1..5000.");
			}
			controller.SetMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, primary, command.intValue, wearable.Root, true);
			ApplyRenderQueueToBindings(target, command.intValue);
		}
		else
		{
			if (!(command.action == "reset-property"))
			{
				throw new InvalidOperationException("Unsupported material action: " + command.action);
			}
			ResetMaterialProperty(target, command, definition, item);
		}
	}

	private static IEnumerable<Material> DistinctBindingMaterials(MaterialTarget target)
	{
		return target.Bindings.Select((BindingTarget binding) => binding.Material).Where((Material material) => (Object)(object)material != (Object)null).GroupBy((Material material) => ((Object)material).GetInstanceID()).Select((IGrouping<int, Material> group) => group.First());
	}

	private static void ApplyFloatToBindings(MaterialTarget target, string propertyName, float value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) if (material.HasProperty("_" + propertyName)) material.SetFloat("_" + propertyName, value);
	}

	private static void ApplyColorToBindings(MaterialTarget target, string propertyName, Color value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) if (material.HasProperty("_" + propertyName)) material.SetColor("_" + propertyName, value);
	}

	private static void ApplyKeywordToBindings(MaterialTarget target, string propertyName, bool value)
	{
		foreach (Material material in DistinctBindingMaterials(target))
		{
			if (value) material.EnableKeyword("_" + propertyName); else material.DisableKeyword("_" + propertyName);
		}
	}

	private static void ApplyTextureToBindings(MaterialTarget target, string propertyName, Texture value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) if (material.HasProperty("_" + propertyName)) material.SetTexture("_" + propertyName, value);
	}

	private static void ApplyTextureOffsetToBindings(MaterialTarget target, string propertyName, Vector2 value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) if (material.HasProperty("_" + propertyName)) material.SetTextureOffset("_" + propertyName, value);
	}

	private static void ApplyTextureScaleToBindings(MaterialTarget target, string propertyName, Vector2 value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) if (material.HasProperty("_" + propertyName)) material.SetTextureScale("_" + propertyName, value);
	}

	private static void ApplyShaderToBindings(MaterialTarget target, Shader shader, int? renderQueue)
	{
		foreach (Material material in DistinctBindingMaterials(target))
		{
			int num = material.renderQueue;
			material.shader = shader;
			material.renderQueue = renderQueue ?? num;
		}
	}

	private static void ApplyRenderQueueToBindings(MaterialTarget target, int value)
	{
		foreach (Material material in DistinctBindingMaterials(target)) material.renderQueue = value;
	}

	private static void ValidatePropertyBindingCoverage(MaterialTarget target, RuntimeCommand command, ShaderPropertyData definition)
	{
		//IL_000e: Unknown result type (might be due to invalid IL or missing references)
		//IL_0014: Invalid comparison between Unknown and I4
		if ((int)definition.Type != 3)
		{
			int num = target.Bindings.Count((BindingTarget binding) => binding.Material.HasProperty("_" + command.propertyName));
			if (num != target.Bindings.Count && !command.allowPartialBindings)
			{
				throw new InvalidOperationException("Property is present on " + num + "/" + target.Bindings.Count + " bindings for " + target.Id + ". Re-run with allowPartialBindings only after reviewing inventory.");
			}
		}
	}

	private unsafe static void RequireType(ShaderPropertyData definition, ShaderPropertyType expected, RuntimeCommand command)
	{
		//IL_0004: Unknown result type (might be due to invalid IL or missing references)
		//IL_0009: Unknown result type (might be due to invalid IL or missing references)
		if (definition == null || definition.Type != expected)
		{
			throw new InvalidOperationException(command.propertyName + " is not a MaterialEditor " + expected.ToString() + " property for this shader.");
		}
	}

	private static void ValidateFloatValue(float value, ShaderPropertyData definition)
	{
		ValidateFinite(value);
		if (definition.MinValue.HasValue && value < definition.MinValue.Value)
		{
			throw new InvalidOperationException("Float value is below the manifest minimum " + FormatFloat(definition.MinValue.Value) + ".");
		}
		if (definition.MaxValue.HasValue && value > definition.MaxValue.Value)
		{
			throw new InvalidOperationException("Float value is above the manifest maximum " + FormatFloat(definition.MaxValue.Value) + ".");
		}
		if (Math.Abs(value) > 1000000f)
		{
			throw new InvalidOperationException("Float value exceeds the generic safety bound.");
		}
	}

	private string ValidateTexturePath(string value, string expectedHash)
	{
		if (string.IsNullOrEmpty(value) || string.IsNullOrEmpty(expectedHash))
		{
			throw new InvalidOperationException("set-texture requires texturePath and textureSha256.");
		}
		string fullPath = Path.GetFullPath(value);
		string value2 = Path.GetFullPath(_textureStagingRoot).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
		if (!fullPath.StartsWith(value2, StringComparison.OrdinalIgnoreCase))
		{
			throw new InvalidOperationException("Texture must be staged inside the controller texture_staging directory.");
		}
		if (!File.Exists(fullPath))
		{
			throw new FileNotFoundException("Staged texture is missing.", fullPath);
		}
		string text = Path.GetExtension(fullPath).ToLowerInvariant();
		if (text != ".png" && text != ".jpg" && text != ".jpeg")
		{
			throw new InvalidOperationException("Only PNG and JPEG textures are accepted.");
		}
		long length = new FileInfo(fullPath).Length;
		if (length <= 0 || length > 67108864)
		{
			throw new InvalidOperationException("Texture file size is outside 1..64 MiB.");
		}
		if (!Sha256File(fullPath).Equals(expectedHash, StringComparison.OrdinalIgnoreCase))
		{
			throw new InvalidOperationException("Staged texture SHA-256 mismatch.");
		}
		return fullPath;
	}

	private static void ResetMaterialProperty(MaterialTarget target, RuntimeCommand command, ShaderPropertyData definition, UndoEntry storedUndo)
	{
		//IL_0241: Unknown result type (might be due to invalid IL or missing references)
		//IL_025c: Unknown result type (might be due to invalid IL or missing references)
		//IL_0220: Unknown result type (might be due to invalid IL or missing references)
		//IL_01f6: Unknown result type (might be due to invalid IL or missing references)
		//IL_0178: Unknown result type (might be due to invalid IL or missing references)
		//IL_01a2: Unknown result type (might be due to invalid IL or missing references)
		//IL_014e: Unknown result type (might be due to invalid IL or missing references)
		//IL_01cc: Unknown result type (might be due to invalid IL or missing references)
		WearableTarget wearable = target.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		Material primary = target.Primary;
		switch (command.propertyType)
		{
		case "Float":
			RequireResetType(target, definition, (ShaderPropertyType)2, command);
			controller.RemoveMaterialFloatProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, true);
			ApplyFloatToBindings(target, command.propertyName, storedUndo.PreviousFloat);
			break;
		case "Color":
			RequireResetType(target, definition, (ShaderPropertyType)1, command);
			controller.RemoveMaterialColorProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, true);
			ApplyColorToBindings(target, command.propertyName, storedUndo.PreviousColor);
			break;
		case "Keyword":
			RequireResetType(target, definition, (ShaderPropertyType)3, command);
			controller.RemoveMaterialKeywordProperty(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, true);
			ApplyKeywordToBindings(target, command.propertyName, storedUndo.PreviousBool);
			break;
		case "Texture":
			RequireResetType(target, definition, (ShaderPropertyType)0, command);
			controller.RemoveMaterialTexture(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, false);
			ApplyTextureToBindings(target, command.propertyName, storedUndo.PreviousTexture);
			break;
		case "TextureOffset":
			RequireResetType(target, definition, (ShaderPropertyType)0, command);
			controller.RemoveMaterialTextureOffset(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, true);
			ApplyTextureOffsetToBindings(target, command.propertyName, storedUndo.PreviousVector);
			break;
		case "TextureScale":
			RequireResetType(target, definition, (ShaderPropertyType)0, command);
			controller.RemoveMaterialTextureScale(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root, true);
			ApplyTextureScaleToBindings(target, command.propertyName, storedUndo.PreviousVector);
			break;
		case "Shader":
			controller.RemoveMaterialShader(wearable.Slot, wearable.ObjectType, primary, wearable.Root, true);
			Shader shader = Shader.Find(storedUndo.PreviousString);
			if ((Object)(object)shader != (Object)null) ApplyShaderToBindings(target, shader, null);
			break;
		case "RenderQueue":
			controller.RemoveMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, primary, wearable.Root, true);
			ApplyRenderQueueToBindings(target, storedUndo.PreviousInt);
			break;
		default:
			throw new InvalidOperationException("Unsupported reset propertyType: " + command.propertyType);
		}
	}

	private static void RequireResetType(MaterialTarget target, ShaderPropertyData definition, ShaderPropertyType expected, RuntimeCommand command)
	{
		//IL_0004: Unknown result type (might be due to invalid IL or missing references)
		if (definition != null)
		{
			RequireType(definition, expected, command);
		}
		else if (!HasStoredOverride(target, command.propertyName, command.propertyType))
		{
			throw new InvalidOperationException("No visible property or stored ME override can be reset: " + command.propertyName);
		}
	}

	private static void ApplyRendererMutation(RendererTarget target, RuntimeCommand command, Transaction transaction)
	{
		//IL_0016: Unknown result type (might be due to invalid IL or missing references)
		//IL_001b: Unknown result type (might be due to invalid IL or missing references)
		//IL_003f: Unknown result type (might be due to invalid IL or missing references)
		//IL_0062: Unknown result type (might be due to invalid IL or missing references)
		//IL_0089: Unknown result type (might be due to invalid IL or missing references)
		//IL_0094: Unknown result type (might be due to invalid IL or missing references)
		//IL_00c5: Unknown result type (might be due to invalid IL or missing references)
		//IL_00c6: Unknown result type (might be due to invalid IL or missing references)
		//IL_00e1: Unknown result type (might be due to invalid IL or missing references)
		//IL_0115: Unknown result type (might be due to invalid IL or missing references)
		//IL_0120: Unknown result type (might be due to invalid IL or missing references)
		//IL_0158: Unknown result type (might be due to invalid IL or missing references)
		//IL_0163: Unknown result type (might be due to invalid IL or missing references)
		RendererProperties val;
		try
		{
			val = (RendererProperties)Enum.Parse(typeof(RendererProperties), command.propertyName, ignoreCase: false);
		}
		catch
		{
			throw new InvalidOperationException("Unknown renderer property: " + command.propertyName);
		}
		if (!Enum.IsDefined(typeof(RendererProperties), val))
		{
			throw new InvalidOperationException("Unknown renderer property: " + command.propertyName);
		}
		ValidateRendererValue(val, command.intValue);
		WearableTarget wearable = target.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		string rendererPropertyValue = controller.GetRendererPropertyValue(wearable.Slot, wearable.ObjectType, target.Renderer, val, wearable.Root);
		UndoEntry item = new UndoEntry
		{
			Kind = "Renderer",
			Wearable = wearable,
			Renderer = target.Renderer,
			RendererProperty = val,
			HadOverride = !string.IsNullOrEmpty(rendererPropertyValue),
			PreviousInt = CurrentRendererValue(target.Renderer, val)
		};
		transaction.Undo.Add(item);
		if (command.action == "set-renderer")
		{
			controller.SetRendererProperty(wearable.Slot, wearable.ObjectType, target.Renderer, val, command.intValue.ToString(CultureInfo.InvariantCulture), wearable.Root, true);
			return;
		}
		if (command.action == "reset-renderer")
		{
			controller.RemoveRendererProperty(wearable.Slot, wearable.ObjectType, target.Renderer, val, wearable.Root, true);
			return;
		}
		throw new InvalidOperationException("Unsupported renderer action: " + command.action);
	}

	private unsafe static void ValidateRendererValue(RendererProperties property, int value)
	{
		//IL_0000: Unknown result type (might be due to invalid IL or missing references)
		//IL_0002: Invalid comparison between Unknown and I4
		if ((int)property == 1)
		{
			if (value < 0 || value > 3)
			{
				throw new InvalidOperationException("ShadowCastingMode must be 0..3.");
			}
		}
		else if (value != 0 && value != 1)
		{
			throw new InvalidOperationException(property.ToString() + " accepts only 0 or 1.");
		}
	}

	private static UndoEntry CaptureMaterialUndo(MaterialTarget target, RuntimeCommand command, ShaderPropertyData definition)
	{
		//IL_009a: Unknown result type (might be due to invalid IL or missing references)
		//IL_0148: Unknown result type (might be due to invalid IL or missing references)
		//IL_01a8: Unknown result type (might be due to invalid IL or missing references)
		//IL_01ad: Unknown result type (might be due to invalid IL or missing references)
		//IL_019f: Unknown result type (might be due to invalid IL or missing references)
		//IL_0187: Unknown result type (might be due to invalid IL or missing references)
		//IL_0210: Unknown result type (might be due to invalid IL or missing references)
		//IL_02f7: Unknown result type (might be due to invalid IL or missing references)
		//IL_0357: Unknown result type (might be due to invalid IL or missing references)
		//IL_035c: Unknown result type (might be due to invalid IL or missing references)
		//IL_034e: Unknown result type (might be due to invalid IL or missing references)
		//IL_0336: Unknown result type (might be due to invalid IL or missing references)
		//IL_03a5: Unknown result type (might be due to invalid IL or missing references)
		//IL_0405: Unknown result type (might be due to invalid IL or missing references)
		//IL_040a: Unknown result type (might be due to invalid IL or missing references)
		//IL_03fc: Unknown result type (might be due to invalid IL or missing references)
		//IL_03e4: Unknown result type (might be due to invalid IL or missing references)
		//IL_0477: Unknown result type (might be due to invalid IL or missing references)
		//IL_04da: Unknown result type (might be due to invalid IL or missing references)
		WearableTarget wearable = target.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		Material primary = target.Primary;
		UndoEntry undoEntry = new UndoEntry
		{
			Wearable = wearable,
			Material = primary,
			MaterialName = target.Name,
			PropertyName = command.propertyName
		};
		string text = ((command.action == "reset-property") ? command.propertyType : command.action);
		switch (text)
		{
		case "set-float":
		case "Float":
		{
			undoEntry.Kind = "Float";
			float? materialFloatPropertyValue = controller.GetMaterialFloatPropertyValue(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root);
			undoEntry.PreviousFloat = materialFloatPropertyValue ?? (primary.HasProperty("_" + command.propertyName) ? primary.GetFloat("_" + command.propertyName) : 0f);
			undoEntry.HadOverride = materialFloatPropertyValue.HasValue;
			break;
		}
		case "set-color":
		case "Color":
		{
			undoEntry.Kind = "Color";
			Color? materialColorPropertyValue = controller.GetMaterialColorPropertyValue(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root);
			undoEntry.PreviousColor = materialColorPropertyValue ?? (primary.HasProperty("_" + command.propertyName) ? primary.GetColor("_" + command.propertyName) : Color.white);
			undoEntry.HadOverride = materialColorPropertyValue.HasValue;
			break;
		}
		case "set-keyword":
		case "Keyword":
			undoEntry.Kind = "Keyword";
			undoEntry.PreviousBool = primary.IsKeywordEnabled("_" + command.propertyName);
			undoEntry.HadOverride = controller.GetMaterialKeywordPropertyValue(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root).HasValue;
			break;
		case "set-texture":
		case "Texture":
			undoEntry.Kind = "Texture";
			undoEntry.PreviousTexture = (primary.HasProperty("_" + command.propertyName) ? primary.GetTexture("_" + command.propertyName) : null);
			undoEntry.PreviousBytes = TryGetTextureOverrideBytes(controller, wearable, target.Name, command.propertyName);
			undoEntry.HadOverride = undoEntry.PreviousBytes != null;
			break;
		case "set-texture-offset":
		case "TextureOffset":
		{
			undoEntry.Kind = "TextureOffset";
			Vector2? materialTextureOffset = controller.GetMaterialTextureOffset(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root);
			undoEntry.PreviousVector = materialTextureOffset ?? (primary.HasProperty("_" + command.propertyName) ? primary.GetTextureOffset("_" + command.propertyName) : Vector2.zero);
			undoEntry.HadOverride = materialTextureOffset.HasValue;
			break;
		}
		case "set-texture-scale":
		case "TextureScale":
		{
			undoEntry.Kind = "TextureScale";
			Vector2? materialTextureScale = controller.GetMaterialTextureScale(wearable.Slot, wearable.ObjectType, primary, command.propertyName, wearable.Root);
			undoEntry.PreviousVector = materialTextureScale ?? (primary.HasProperty("_" + command.propertyName) ? primary.GetTextureScale("_" + command.propertyName) : Vector2.one);
			undoEntry.HadOverride = materialTextureScale.HasValue;
			break;
		}
		case "set-shader":
		case "Shader":
			undoEntry.Kind = "Shader";
			undoEntry.PreviousString = (((Object)(object)primary.shader == (Object)null) ? string.Empty : ((Object)primary.shader).name);
			undoEntry.HadOverride = !string.IsNullOrEmpty(controller.GetMaterialShader(wearable.Slot, wearable.ObjectType, primary, wearable.Root));
			CaptureMaterialSnapshots(target, undoEntry);
			break;
		case "set-render-queue":
		case "RenderQueue":
			undoEntry.Kind = "RenderQueue";
			undoEntry.PreviousInt = primary.renderQueue;
			undoEntry.HadOverride = controller.GetMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, primary, wearable.Root).HasValue;
			break;
		default:
			throw new InvalidOperationException("Cannot capture undo for action/property type: " + text);
		}
		return undoEntry;
	}

	private MutationState RevertLast(RuntimeCommand command, RuntimeModel model)
	{
		if (_history.Count == 0)
		{
			throw new InvalidOperationException("No controller transaction is available to revert.");
		}
		Transaction transaction = _history[_history.Count - 1];
		if (!string.IsNullOrEmpty(command.transactionId) && command.transactionId != transaction.Id)
		{
			throw new InvalidOperationException("Only the latest transaction can be reverted. Latest=" + transaction.Id);
		}
		if (transaction.InventoryId != model.InventoryId)
		{
			throw new InvalidOperationException("Worn-item structure changed; refusing to apply stale undo references.");
		}
		int count = transaction.Undo.Count;
		_history.RemoveAt(_history.Count - 1);
		RollbackTransaction(transaction);
		return new MutationState
		{
			transactionId = transaction.Id,
			action = "revert-last",
			targetCount = count,
			status = "REVERTED",
			canPersistOnlyIfUserSaves = true
		};
	}

	private static void RollbackTransaction(Transaction transaction)
	{
		List<Exception> list = new List<Exception>();
		for (int num = transaction.Undo.Count - 1; num >= 0; num--)
		{
			try
			{
				RestoreUndo(transaction.Undo[num]);
			}
			catch (Exception item)
			{
				list.Add(item);
			}
			finally
			{
				DisposeUndo(transaction.Undo[num]);
			}
		}
		if (list.Count > 0)
		{
			throw new InvalidOperationException("One or more transaction rollback entries failed: " + string.Join(" | ", list.Select((Exception ex) => ex.GetType().Name + ": " + ex.Message).ToArray()));
		}
	}

	private static void RestoreUndo(UndoEntry undo)
	{
		//IL_006b: Unknown result type (might be due to invalid IL or missing references)
		//IL_0077: Unknown result type (might be due to invalid IL or missing references)
		//IL_0035: Unknown result type (might be due to invalid IL or missing references)
		//IL_0041: Unknown result type (might be due to invalid IL or missing references)
		//IL_00d9: Unknown result type (might be due to invalid IL or missing references)
		//IL_00b2: Unknown result type (might be due to invalid IL or missing references)
		//IL_013b: Unknown result type (might be due to invalid IL or missing references)
		//IL_0114: Unknown result type (might be due to invalid IL or missing references)
		//IL_0121: Unknown result type (might be due to invalid IL or missing references)
		//IL_019d: Unknown result type (might be due to invalid IL or missing references)
		//IL_0176: Unknown result type (might be due to invalid IL or missing references)
		//IL_0206: Unknown result type (might be due to invalid IL or missing references)
		//IL_0286: Unknown result type (might be due to invalid IL or missing references)
		//IL_025f: Unknown result type (might be due to invalid IL or missing references)
		//IL_026c: Unknown result type (might be due to invalid IL or missing references)
		//IL_01e0: Unknown result type (might be due to invalid IL or missing references)
		//IL_02e8: Unknown result type (might be due to invalid IL or missing references)
		//IL_02c1: Unknown result type (might be due to invalid IL or missing references)
		//IL_02ce: Unknown result type (might be due to invalid IL or missing references)
		//IL_0345: Unknown result type (might be due to invalid IL or missing references)
		//IL_0323: Unknown result type (might be due to invalid IL or missing references)
		//IL_03a1: Unknown result type (might be due to invalid IL or missing references)
		//IL_0380: Unknown result type (might be due to invalid IL or missing references)
		if (undo.Kind == "MakerNativeAnatomy")
		{
			if ((Object)(object)undo.Character == (Object)null || undo.PreviousNativeAnatomy == null || undo.PreviousNativeAnatomy.nativeBody == null)
			{
				throw new InvalidOperationException("Maker native-anatomy undo state is no longer available.");
			}
			ApplyNativeBodyState(undo.Character, undo.PreviousNativeAnatomy.nativeBody);
			Dictionary<string, AbmxBoneState> previous = (undo.PreviousNativeAnatomy.abmxResidual ?? new AbmxBoneState[0]).ToDictionary((AbmxBoneState item) => item.boneName, StringComparer.Ordinal);
			List<AbmxBoneState> restore = new List<AbmxBoneState>();
			foreach (string boneName in undo.NativeAnatomyTouchedAbmxBones ?? new string[0])
			{
				if (previous.TryGetValue(boneName, out AbmxBoneState state))
				{
					restore.Add(state);
				}
				else
				{
					restore.Add(new AbmxBoneState
					{
						boneName = boneName,
						scale = new float[3] { 1f, 1f, 1f },
						length = 1f,
						position = new float[3] { 0f, 0f, 0f },
						rotation = new float[3] { 0f, 0f, 0f },
						coordinateSpecific = false
					});
				}
			}
			if (restore.Count > 0) ApplyAbmxResidual(undo.Character, restore.ToArray());
			BoneController boneController = ((Component)undo.Character).GetComponent<BoneController>();
			if ((Object)(object)boneController != (Object)null) boneController.NeedsBaselineUpdate = true;
			return;
		}
		if (undo.Kind == "MakerBodyRender")
		{
			if ((Object)(object)undo.Character == (Object)null)
			{
				throw new InvalidOperationException("Maker body-render undo character is no longer available.");
			}
			ApplyMakerBodyRenderValues(undo.Character, undo.RestoreSkinMainColor, undo.PreviousSkinMainColor, undo.RestoreSkinSubColor, undo.PreviousSkinSubColor, undo.RestoreSkinGlossPower, undo.PreviousSkinGlossPower);
			return;
		}
		WearableTarget wearable = undo.Wearable;
		MaterialEditorCharaController controller = wearable.Character.Controller;
		if (undo.Kind == "Renderer")
		{
			if (undo.HadOverride)
			{
				controller.SetRendererProperty(wearable.Slot, wearable.ObjectType, undo.Renderer, undo.RendererProperty, undo.PreviousInt.ToString(CultureInfo.InvariantCulture), wearable.Root, true);
			}
			else
			{
				controller.RemoveRendererProperty(wearable.Slot, wearable.ObjectType, undo.Renderer, undo.RendererProperty, wearable.Root, true);
			}
			return;
		}
		Material material = undo.Material;
		if (undo.Kind == "Float")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialFloatProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousFloat, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialFloatProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, true);
			}
		}
		else if (undo.Kind == "Color")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialColorProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousColor, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialColorProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, true);
			}
		}
		else if (undo.Kind == "Keyword")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialKeywordProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousBool, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialKeywordProperty(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, true);
			}
		}
		else if (undo.Kind == "Texture")
		{
			if (undo.HadOverride && undo.PreviousBytes != null)
			{
				controller.SetMaterialTexture(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousBytes, wearable.Root);
				return;
			}
			controller.RemoveMaterialTexture(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, false);
			MaterialAPI.SetTexture(wearable.Root, undo.MaterialName, undo.PropertyName, undo.PreviousTexture);
		}
		else if (undo.Kind == "TextureOffset")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialTextureOffset(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousVector, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialTextureOffset(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, true);
			}
		}
		else if (undo.Kind == "TextureScale")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialTextureScale(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, undo.PreviousVector, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialTextureScale(wearable.Slot, wearable.ObjectType, material, undo.PropertyName, wearable.Root, true);
			}
		}
		else if (undo.Kind == "Shader")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialShader(wearable.Slot, wearable.ObjectType, material, undo.PreviousString, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialShader(wearable.Slot, wearable.ObjectType, material, wearable.Root, true);
			}
			RestoreMaterialSnapshots(undo);
		}
		else if (undo.Kind == "RenderQueue")
		{
			if (undo.HadOverride)
			{
				controller.SetMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, material, undo.PreviousInt, wearable.Root, true);
			}
			else
			{
				controller.RemoveMaterialShaderRenderQueue(wearable.Slot, wearable.ObjectType, material, wearable.Root, true);
			}
		}
		MaterialTarget rollbackTarget = new MaterialTarget
		{
			Primary = material,
			Name = undo.MaterialName,
			Wearable = wearable
		};
		foreach (Renderer renderer2 in GetCompleteRenderers(wearable.Root))
		{
			Material[] materials = renderer2.sharedMaterials ?? new Material[0];
			foreach (Material material2 in materials)
			{
				if ((Object)(object)material2 != (Object)null && NormalizeName(((Object)material2).name) == undo.MaterialName)
				{
					rollbackTarget.Bindings.Add(new BindingTarget { Material = material2 });
				}
			}
		}
		if (undo.Kind == "Float") ApplyFloatToBindings(rollbackTarget, undo.PropertyName, undo.PreviousFloat);
		else if (undo.Kind == "Color") ApplyColorToBindings(rollbackTarget, undo.PropertyName, undo.PreviousColor);
		else if (undo.Kind == "Keyword") ApplyKeywordToBindings(rollbackTarget, undo.PropertyName, undo.PreviousBool);
		else if (undo.Kind == "Texture") ApplyTextureToBindings(rollbackTarget, undo.PropertyName, undo.PreviousTexture);
		else if (undo.Kind == "TextureOffset") ApplyTextureOffsetToBindings(rollbackTarget, undo.PropertyName, undo.PreviousVector);
		else if (undo.Kind == "TextureScale") ApplyTextureScaleToBindings(rollbackTarget, undo.PropertyName, undo.PreviousVector);
		else if (undo.Kind == "RenderQueue") ApplyRenderQueueToBindings(rollbackTarget, undo.PreviousInt);
	}

	private void ClearHistoryIfInventoryChanged(string inventoryId)
	{
		if (!string.IsNullOrEmpty(_historyInventoryId) && _historyInventoryId != inventoryId)
		{
			DisposeHistory();
			Logger.LogWarning((object)"Wearable structure changed; controller undo history was cleared.");
		}
		_historyInventoryId = inventoryId;
	}

	private static void CaptureMaterialSnapshots(MaterialTarget target, UndoEntry undo)
	{
		//IL_006b: Unknown result type (might be due to invalid IL or missing references)
		//IL_0072: Expected O, but got Unknown
		HashSet<int> hashSet = new HashSet<int>();
		List<Material> list = target.Bindings.Select((BindingTarget binding) => binding.Material).ToList();
		list.Add(target.Primary);
		try
		{
			foreach (Material item in list)
			{
				if (!((Object)(object)item == (Object)null) && hashSet.Add(((Object)item).GetInstanceID()))
				{
					Material val = new Material(item);
					((Object)val).hideFlags = (HideFlags)61;
					((Object)val).name = ((Object)item).name + "__kkme_undo_snapshot";
					undo.MaterialSnapshots.Add(new MaterialSnapshotBinding
					{
						Live = item,
						Snapshot = val
					});
				}
			}
		}
		catch
		{
			DisposeUndo(undo);
			throw;
		}
		if (undo.MaterialSnapshots.Count == 0)
		{
			throw new InvalidOperationException("Shader undo could not snapshot any live material bindings for " + target.Id + ".");
		}
	}

	private static void RestoreMaterialSnapshots(UndoEntry undo)
	{
		foreach (MaterialSnapshotBinding materialSnapshot in undo.MaterialSnapshots)
		{
			if ((Object)(object)materialSnapshot.Live == (Object)null || (Object)(object)materialSnapshot.Snapshot == (Object)null)
			{
				throw new InvalidOperationException("A shader undo material snapshot is no longer available.");
			}
			materialSnapshot.Live.CopyPropertiesFromMaterial(materialSnapshot.Snapshot);
		}
	}

	private static void DisposeUndo(UndoEntry undo)
	{
		foreach (MaterialSnapshotBinding materialSnapshot in undo.MaterialSnapshots)
		{
			if ((Object)(object)materialSnapshot.Snapshot != (Object)null)
			{
				Object.Destroy((Object)(object)materialSnapshot.Snapshot);
			}
			materialSnapshot.Live = null;
			materialSnapshot.Snapshot = null;
		}
		undo.MaterialSnapshots.Clear();
		undo.Material = null;
		undo.Renderer = null;
		undo.Wearable = null;
		undo.Character = null;
		undo.PreviousTexture = null;
		undo.PreviousBytes = null;
	}

	private static void DisposeTransaction(Transaction transaction)
	{
		foreach (UndoEntry item in transaction.Undo)
		{
			DisposeUndo(item);
		}
	}

	private void DisposeHistory()
	{
		foreach (Transaction item in _history)
		{
			DisposeTransaction(item);
		}
		_history.Clear();
		_historyInventoryId = string.Empty;
	}

	private HistoryState[] CaptureHistory()
	{
		return _history.Select((Transaction transaction) => new HistoryState
		{
			transactionId = transaction.Id,
			inventoryId = transaction.InventoryId,
			action = transaction.Action,
			targetCount = transaction.Undo.Count,
			createdUtc = transaction.CreatedUtc,
			isLatest = (transaction == _history[_history.Count - 1])
		}).ToArray();
	}

	private static void ValidateFinite(params float[] values)
	{
		foreach (float num in values)
		{
			if (float.IsNaN(num) || float.IsInfinity(num) || Math.Abs(num) > 1000000f)
			{
				throw new InvalidOperationException("Numeric value must be finite and inside the generic safety bound.");
			}
		}
	}

	private static string CharacterId(ChaControl character)
	{
		return "cha-" + ((uint)((Object)character).GetInstanceID()).ToString("X8", CultureInfo.InvariantCulture).ToLowerInvariant();
	}

	private static string TransformPath(Transform root, Transform value)
	{
		List<string> list = new List<string>();
		Transform val = value;
		while ((Object)(object)val != (Object)null)
		{
			list.Add(NormalizeName(((Object)val).name));
			if ((Object)(object)val == (Object)(object)root)
			{
				break;
			}
			val = val.parent;
		}
		list.Reverse();
		return string.Join("/", list.ToArray());
	}

	private static string NormalizeName(string value)
	{
		if (!string.IsNullOrEmpty(value))
		{
			return value.Replace("(Instance)", string.Empty).Trim();
		}
		return string.Empty;
	}

	private static string FormatFloat(float value)
	{
		return value.ToString("R", CultureInfo.InvariantCulture);
	}

	private static string FormatColor(Color value)
	{
		//IL_0008: Unknown result type (might be due to invalid IL or missing references)
		//IL_001e: Unknown result type (might be due to invalid IL or missing references)
		//IL_0034: Unknown result type (might be due to invalid IL or missing references)
		//IL_004a: Unknown result type (might be due to invalid IL or missing references)
		return FormatFloat(value.r) + "," + FormatFloat(value.g) + "," + FormatFloat(value.b) + "," + FormatFloat(value.a);
	}

	private static string FormatVector2(Vector2 value)
	{
		//IL_0000: Unknown result type (might be due to invalid IL or missing references)
		//IL_0010: Unknown result type (might be due to invalid IL or missing references)
		return FormatFloat(value.x) + "," + FormatFloat(value.y);
	}

	private static string TextureSummary(Texture texture)
	{
		if (!((Object)(object)texture == (Object)null))
		{
			return NormalizeName(((Object)texture).name) + "|" + texture.width + "x" + texture.height + "|" + ((object)texture).GetType().Name;
		}
		return "<null>";
	}

	private static string Sha256Text(string value)
	{
		return Sha256Bytes(Encoding.UTF8.GetBytes(value ?? string.Empty));
	}

	private static string Sha256File(string path)
	{
		using FileStream inputStream = File.OpenRead(path);
		using SHA256 sHA = SHA256.Create();
		return BitConverter.ToString(sHA.ComputeHash(inputStream)).Replace("-", string.Empty);
	}

	private static string Sha256Bytes(byte[] value)
	{
		using SHA256 sHA = SHA256.Create();
		return BitConverter.ToString(sHA.ComputeHash(value)).Replace("-", string.Empty);
	}
}
