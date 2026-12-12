using System;
class QuaternionRoundtripTest {
 static void Reject(float[] a,float[] b) { try { KKCharaQuaternionRoundtripR044.Validate(a,b); } catch(InvalidOperationException) { return; } throw new Exception("Expected rejection"); }
 static int Main() {
  float[] unit={0,0,0,1};
  KKCharaQuaternionRoundtripR044.Validate(unit,unit);
  float[] q={-.707566f,-.588882f,-.204615f,.3327175f};
  double n=0; foreach(float x in q)n+=x*x; for(int i=0;i<4;i++)q[i]=(float)(q[i]/Math.Sqrt(n));
  float[] b=(float[])q.Clone();b[3]-=.00000006f;
  KKCharaQuaternionRoundtripR044.Validate(q,b);
  b=(float[])q.Clone();b[0]+=.000001f;Reject(q,b);
  Reject(unit,new float[]{0,0,0,-1});
  Reject(unit,new float[]{0,0,0,0});
  Reject(unit,new float[]{float.NaN,0,0,1});
  Reject(unit,new float[]{float.PositiveInfinity,0,0,1});
  Reject(unit,new float[]{0,0,1});
  Console.WriteLine("PASS_R044_QUATERNION_ROUNDTRIP_8_CASES");return 0;
 }
}
