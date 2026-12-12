using System;
// Only the float32 quaternion normalization incurred by Unity serialization.
// Position, scale, hierarchy, mesh bytes and component payload remain exact.
public static class KKCharaQuaternionRoundtripR044
{
    public static double Validate(float[] expected, float[] actual)
    {
        if (expected.Length != 4 || actual.Length != 4) throw new InvalidOperationException("Quaternion dimension changed");
        double delta = 0, en = 0, an = 0;
        for (int i = 0; i < 4; i++)
        {
            if (float.IsNaN(expected[i]) || float.IsInfinity(expected[i]) || float.IsNaN(actual[i]) || float.IsInfinity(actual[i]))
                throw new InvalidOperationException("Nonfinite quaternion");
            delta = Math.Max(delta, Math.Abs((double)expected[i] - actual[i]));
            en += (double)expected[i] * expected[i]; an += (double)actual[i] * actual[i];
        }
        if (Math.Abs(en - 1) > 0.000002 || Math.Abs(an - 1) > 0.000002 || delta > 0.0000002)
            throw new InvalidOperationException("Local rotation changed beyond float32 serialization tolerance: " + delta);
        return delta;
    }
}
