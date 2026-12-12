namespace KKChara.BepInEx
{
    internal static class SliderContract
    {
        public static readonly string[] FaceNames =
        {
            "face_base_width", "upper_face_depth", "upper_face_height", "upper_face_size",
            "lower_face_depth", "lower_face_width", "lower_chin_height", "lower_chin_depth",
            "chin_height", "chin_width", "chin_depth", "chin_tip_height", "chin_tip_depth",
            "chin_tip_width", "cheekbone_width", "cheekbone_depth", "cheek_width", "cheek_depth",
            "cheek_height", "eyebrow_height", "eyebrow_horizontal", "eyebrow_angle_z",
            "eyebrow_inner_shape", "eyebrow_outer_shape", "upper_eyelid_shape_1",
            "upper_eyelid_shape_2", "upper_eyelid_shape_3", "lower_eyelid_shape_1",
            "lower_eyelid_shape_2", "lower_eyelid_shape_3", "eye_height", "eye_horizontal",
            "eye_depth", "eye_tilt", "eye_vertical_size", "eye_horizontal_size",
            "inner_eye_horizontal", "outer_eye_height", "nose_tip_height", "nose_height",
            "nose_bridge_height", "mouth_height", "mouth_width", "mouth_depth",
            "upper_mouth_shape", "lower_mouth_shape", "mouth_corner_shape", "ear_size",
            "ear_angle_y", "ear_angle_z", "upper_ear_shape", "lower_ear_shape",
        };

        public static readonly string[] BodyNames =
        {
            "height", "head_size", "neck_width", "neck_depth", "bust_size", "bust_height",
            "bust_spread", "bust_horizontal", "bust_angle", "bust_pointiness", "bust_shape",
            "areola_bulge", "nipple_width", "nipple_erection", "torso_shoulder_width",
            "torso_shoulder_depth", "upper_torso_width", "upper_torso_depth", "lower_torso_width",
            "lower_torso_depth", "waist_height", "belly", "upper_waist_width", "upper_waist_depth",
            "lower_waist_width", "lower_waist_depth", "hip_size", "hip_angle", "upper_thigh_width",
            "upper_thigh_depth", "lower_thigh_width", "lower_thigh_depth", "below_knee_width",
            "below_knee_depth", "calf", "ankle_width", "ankle_depth", "shoulder_width",
            "shoulder_depth", "upper_arm_width", "upper_arm_depth", "elbow_width", "elbow_depth",
            "forearm",
        };

        public static readonly string[] BodyBoneNames =
        {
            "cf_j_hips", "cf_j_spine01", "cf_j_spine03", "cf_j_neck", "cf_j_head",
            "cf_j_shoulder_L", "cf_j_arm00_L", "cf_j_forearm01_L", "cf_j_hand_L",
            "cf_j_shoulder_R", "cf_j_arm00_R", "cf_j_forearm01_R", "cf_j_hand_R",
            "cf_j_thigh00_L", "cf_j_leg01_L", "cf_j_foot_L", "cf_j_toes_L",
            "cf_j_thigh00_R", "cf_j_leg01_R", "cf_j_foot_R", "cf_j_toes_R",
        };
    }
}
