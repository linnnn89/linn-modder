using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class HeadFitControl {
        public string name, kind, bone; public int index, axis;
        public float initial, lower, upper, step, maxStep;
    }
    [Serializable] public sealed class HeadFitMesh {
        public string renderer, topologySha256; public int vertices;
    }
    [Serializable] public sealed class HeadFitMetric {
        public string name, label, renderer, operation, relation="equal", referenceRenderer;
        public int[] indices, referenceIndices; public int axis, sampleAxis=1;
        public float sampleAt, target, tolerance=.001f;
    }
    [Serializable] public sealed class HeadFitJob {
        public string schema, sourceLabel; public int expectedHeadId, maxIterations=20, settleFrames=4;
        public float maxSeconds=180, neckTolerance=.00002f;
        public float[] initialFace, sourceWorldTranslation; public string fixedRenderer="cf_O_face"; public int[] fixedNeckIndices;
        public HeadFitControl[] controls; public HeadFitMesh[] meshes; public HeadFitMetric[] metrics;
    }
    [Serializable] public sealed class HeadFitBone {
        public string bone; public float[] scale=new[]{1f,1f,1f}, position=new float[3], rotation=new float[3];
        public float length=1;
    }
    [Serializable] public sealed class HeadFitMetricResult {
        public string name,label,relation; public float target,actual,error,tolerance; public bool passed;
    }
    [Serializable] public sealed class HeadFitReport {
        public string schema="kkchara.head-cut-fit-result.v1", status, sourceLabel, jobPath, beforeCard, candidateCard, completeHead;
        public int iterations, evaluations; public float elapsedSeconds, neckMaxDisplacement;
        public int runtimeSamples, refinements; public float finalPredictionMaxError;
        public string algorithm="sample native local transforms; active-set box-constrained in-memory skinning solve; live recapture";
        public bool constraintsPassed, originalCardRestored, userVisualAccepted, toleranceFeasibilityUsed;
        public bool headModifiersCoordinateIndependent; public int originalCoordinate;
        public float[] face, values, costHistory; public HeadFitBone[] abmx;
        public HeadFitMetricResult[] metrics; public string message;
    }

    public sealed partial class LiveMakerControl
    {
        private static Type HFCompatibility() {
            foreach(var a in AppDomain.CurrentDomain.GetAssemblies()) {
                var t=a.GetType("KKChara.BepInEx.ExternalPluginCompatibility",false);
                if(t!=null && t.GetMethod("ApplyAbmxModifiers")!=null)return t;
            }
            throw new InvalidOperationException("KKLive core ABMX compatibility service is unavailable.");
        }
        private static void HFAbmx(ChaControl cha,HeadFitBone[] bones) {
            var method=HFCompatibility().GetMethod("ApplyAbmxModifiers");
            var type=method.GetParameters()[1].ParameterType.GetElementType();var array=Array.CreateInstance(type,bones.Length);
            for(int i=0;i<bones.Length;i++) {
                var b=bones[i];var obj=Activator.CreateInstance(type);
                type.GetField("bone").SetValue(obj,b.bone);type.GetField("length").SetValue(obj,1f);
                foreach(var name in new[]{"scale","position","rotation"}){var field=type.GetField(name);var vector=Activator.CreateInstance(field.FieldType);var values=name=="scale"?b.scale:name=="position"?b.position:b.rotation;int axis=0;foreach(var component in new[]{"x","y","z"})field.FieldType.GetField(component).SetValue(vector,values[axis++]);field.SetValue(obj,vector);}
                array.SetValue(obj,i);
            }
            method.Invoke(null,new object[]{cha,array,true});
        }
        private static void HFPortable(ChaControl cha,HeadFitBone[] bones) {
            var type=Type.GetType("KKABMX.Core.BoneController, KKABMX");var controller=cha.gameObject.GetComponent(type);
            var getter=type.GetMethod("GetModifier",new[]{typeof(string)});
            foreach(var b in bones) {
                var modifier=getter.Invoke(controller,new object[]{b.bone});
                if(modifier==null)throw new InvalidOperationException("Missing solved bone modifier: "+b.bone);
                // KKABMX 4.4.6.3's zero-argument helper keeps coordinate 0, which can
                // discard a solution made in another outfit. Preserve the ACTIVE data.
                var selected=modifier.GetType().GetMethod("GetModifier",new[]{typeof(ChaFileDefine.CoordinateType)}).Invoke(modifier,new object[]{cha.fileStatus.coordinateType});
                var copy=selected.GetType().GetMethod("Clone").Invoke(selected,null);
                var property=modifier.GetType().GetProperty("CoordinateModifiers");
                var single=Array.CreateInstance(property.PropertyType.GetElementType(),1);single.SetValue(copy,0);
                property.SetValue(modifier,single,null);
            }
        }
        private static HeadFitBone[] HFBones(HeadFitJob job,float[] x) {
            var list=new List<HeadFitBone>();
            for(int i=0;i<x.Length;i++) {
                var c=job.controls[i];if(c.kind=="face")continue;
                var b=list.Find(v=>v.bone==c.bone);if(b==null){b=new HeadFitBone{bone=c.bone};list.Add(b);}
                var a=c.kind=="scale"?b.scale:c.kind=="position"?b.position:b.rotation;
                if(c.axis==-1){for(int k=0;k<3;k++)a[k]=x[i];}else a[c.axis]=x[i];
            }
            return list.ToArray();
        }
        private static void HFApply(ChaControl cha,HeadFitJob job,float[] x) {
            for(int i=0;i<job.initialFace.Length;i++)cha.SetShapeFaceValue(i,job.initialFace[i]);
            for(int i=0;i<x.Length;i++)if(job.controls[i].kind=="face")cha.SetShapeFaceValue(job.controls[i].index,x[i]);
            cha.UpdateShapeFaceValueFromCustomInfo();cha.UpdateShapeFace();
            HFAbmx(cha,HFBones(job,x));
        }
        private static string HFTopology(Mesh mesh) {
            using(var s=new MemoryStream())using(var w=new BinaryWriter(s)) {
                w.Write(mesh.vertexCount);w.Write(mesh.subMeshCount);
                for(int i=0;i<mesh.subMeshCount;i++){var ts=mesh.GetTriangles(i);w.Write(ts.Length);foreach(var n in ts)w.Write(n);}
                return Hash(s.ToArray());
            }
        }
        private static Dictionary<string,Vector3[]> HFPoints(Dictionary<string,SkinnedMeshRenderer> renderers,Transform frame) {
            var result=new Dictionary<string,Vector3[]>();
            foreach(var pair in renderers)result[pair.Key]=HNeutral(pair.Value.sharedMesh,pair.Value,frame.worldToLocalMatrix*pair.Value.localToWorldMatrix,frame);
            return result;
        }
        private static float HFMeasure(Vector3[] points,int[] ids,string op,int axis,int sampleAxis,float at) {
            if(op=="extreme") {int best=ids[0];foreach(var i in ids)if(points[i][sampleAxis]>points[best][sampleAxis])best=i;return points[best][axis];}
            if(op=="profile") {
                var p=new List<Vector3>();foreach(var i in ids)p.Add(points[i]);p.Sort((a,b)=>a[sampleAxis].CompareTo(b[sampleAxis]));
                if(at<=p[0][sampleAxis])return p[0][axis];
                for(int i=1;i<p.Count;i++)if(at<=p[i][sampleAxis])return Mathf.Lerp(p[i-1][axis],p[i][axis],(at-p[i-1][sampleAxis])/Mathf.Max(1e-9f,p[i][sampleAxis]-p[i-1][sampleAxis]));
                return p[p.Count-1][axis];
            }
            float lo=float.PositiveInfinity,hi=float.NegativeInfinity,sum=0;int count=ids==null||ids.Length==0?points.Length:ids.Length;
            for(int j=0;j<count;j++){float v=points[ids==null||ids.Length==0?j:ids[j]][axis];lo=Mathf.Min(lo,v);hi=Mathf.Max(hi,v);sum+=v;}
            if(op=="min")return lo;if(op=="max")return hi;if(op=="extent"||op=="ratio")return hi-lo;if(op=="mean")return sum/count;return (lo+hi)*.5f;
        }
        private static float[] HFMetrics(HeadFitJob job,Dictionary<string,Vector3[]> points) {
            var values=new float[job.metrics.Length];
            for(int i=0;i<values.Length;i++) {
                var m=job.metrics[i];float v=HFMeasure(points[m.renderer],m.indices,m.operation,m.axis,m.sampleAxis,m.sampleAt);
                if(m.operation=="ratio") {float r=HFMeasure(points[m.referenceRenderer],m.referenceIndices,"extent",m.axis,1,0);if(r<1e-8f)throw new InvalidOperationException("Zero reference extent: "+m.name);v/=r;}
                values[i]=v;
            }
            return values;
        }
        private static double HFError(HeadFitMetric m,float v) {
            double r=(v-m.target)/m.tolerance;if(m.relation=="minimum")r=Math.Min(0,r);if(m.relation=="maximum")r=Math.Max(0,r);return r;
        }
        private static double HFFitError(HeadFitMetric metric,float value,bool feasibility) {
            double r=HFError(metric,value);
            // A least-squares optimum can miss one tolerance even when a feasible
            // point exists. Later refinements target the inner 90% of each band.
            // HFPass still checks the original, unmodified user tolerances.
            return feasibility?Math.Sign(r)*Math.Max(0,Math.Abs(r)-.9):r;
        }
        private static double HFCost(HeadFitJob job,float[] values,bool feasibility) {double sum=0;for(int i=0;i<values.Length;i++){double r=HFFitError(job.metrics[i],values[i],feasibility);sum+=r*r;}return sum;}
        private static bool HFPass(HeadFitJob job,float[] values) {for(int i=0;i<values.Length;i++)if(Math.Abs(HFError(job.metrics[i],values[i]))>1)return false;return true;}
        private static double[] HFSolve(double[,] a,double[] b) {
            int n=b.Length;var c=(double[,])a.Clone();var x=(double[])b.Clone();
            for(int i=0;i<n;i++) {
                int p=i;for(int r=i+1;r<n;r++)if(Math.Abs(c[r,i])>Math.Abs(c[p,i]))p=r;
                if(Math.Abs(c[p,i])<1e-14)throw new InvalidOperationException("Singular bounded fit system.");
                for(int k=i;k<n;k++){double tmp=c[i,k];c[i,k]=c[p,k];c[p,k]=tmp;}double bv=x[i];x[i]=x[p];x[p]=bv;
                double div=c[i,i];for(int k=i;k<n;k++)c[i,k]/=div;x[i]/=div;
                for(int r=0;r<n;r++)if(r!=i){double f=c[r,i];for(int k=i;k<n;k++)c[r,k]-=f*c[i,k];x[r]-=f*x[i];}
            }
            return x;
        }
        private static float HFNeck(HeadFitJob j,Dictionary<string,Vector3[]> p,Vector3[] baseline) {
            float d=0;for(int i=0;i<j.fixedNeckIndices.Length;i++)d=Mathf.Max(d,Vector3.Distance(p[j.fixedRenderer][j.fixedNeckIndices[i]],baseline[i]));return d;
        }
        private static double[] HFSolveBox(double[,] normal,double[] rhs,double[] lower,double[] upper) {
            int n=rhs.Length;var z=new double[n];var state=new int[n];
            for(int i=0;i<n;i++){z[i]=Math.Max(lower[i],Math.Min(upper[i],0));if(z[i]<=lower[i]+1e-10)state[i]=-1;else if(z[i]>=upper[i]-1e-10)state[i]=1;}
            for(int iteration=0;iteration<8*n;iteration++) {
                var free=new List<int>();for(int i=0;i<n;i++)if(state[i]==0)free.Add(i);
                if(free.Count>0) {
                    var a=new double[free.Count,free.Count];var b=new double[free.Count];
                    for(int i=0;i<free.Count;i++){int row=free[i];b[i]=rhs[row];for(int k=0;k<n;k++)if(state[k]!=0)b[i]-=normal[row,k]*z[k];for(int j=0;j<free.Count;j++)a[i,j]=normal[row,free[j]];}
                    var wanted=HFSolve(a,b);double alpha=1;int hit=-1,hitState=0;
                    for(int i=0;i<free.Count;i++) {
                        int k=free[i];double direction=wanted[i]-z[k];
                        if(wanted[i]<lower[k]&&direction<0){double t=(lower[k]-z[k])/direction;if(t<alpha){alpha=Math.Max(0,t);hit=k;hitState=-1;}}
                        if(wanted[i]>upper[k]&&direction>0){double t=(upper[k]-z[k])/direction;if(t<alpha){alpha=Math.Max(0,t);hit=k;hitState=1;}}
                    }
                    for(int i=0;i<free.Count;i++){int k=free[i];z[k]=Math.Max(lower[k],Math.Min(upper[k],z[k]+alpha*(wanted[i]-z[k])));}
                    if(hit>=0){z[hit]=hitState<0?lower[hit]:upper[hit];state[hit]=hitState;continue;}
                }
                int release=-1;double violation=1e-7;
                for(int i=0;i<n;i++)if(state[i]!=0){double gradient=-rhs[i];for(int k=0;k<n;k++)gradient+=normal[i,k]*z[k];double bad=state[i]*gradient;if(bad>violation){violation=bad;release=i;}}
                if(release<0)return z;state[release]=0;
            }
            return z;
        }
        private static void HFIndices(int[] ids,int count,bool required) {
            if(required&&(ids==null||ids.Length==0))throw new InvalidOperationException("Required semantic region missing.");
            if(ids!=null)foreach(var i in ids)if(i<0||i>=count)throw new InvalidOperationException("Semantic vertex index outside mesh.");
        }
        private static void HFValidate(HeadFitJob j,ChaControl cha,Dictionary<string,SkinnedMeshRenderer> rs,Transform frame) {
            if(j.schema!="kkchara.head-cut-fit-job.v1"||j.expectedHeadId!=cha.chaFile.custom.face.headId)throw new InvalidOperationException("Head fit schema or native head ID differs.");
            if(j.maxIterations<1||j.maxIterations>40||j.settleFrames<2||j.settleFrames>30)throw new InvalidOperationException("Invalid iteration/frame limits.");
            Finite(j.maxSeconds,1,600);Finite(j.neckTolerance,1e-7f,.001f);Vector(j.initialFace,cha.chaFile.custom.face.shapeValueFace.Length,0,1);
            if(j.controls==null||j.controls.Length<1||j.controls.Length>48||j.metrics==null||j.metrics.Length<1||j.metrics.Length>128)throw new InvalidOperationException("Invalid fit controls/metrics.");
            var names=new HashSet<string>();var fields=new HashSet<string>();
            foreach(var c in j.controls) {
                if(string.IsNullOrEmpty(c.name)||!names.Add(c.name))throw new InvalidOperationException("Duplicate/missing parameter name.");
                if(c.kind!="face"&&c.kind!="position"&&c.kind!="scale"&&c.kind!="rotation")throw new InvalidOperationException("Unsupported control kind.");
                if(c.kind=="face") {if(c.index<0||c.index>=j.initialFace.Length)throw new InvalidOperationException("Invalid face slider.");Finite(c.lower,0,1);Finite(c.upper,0,1);}
                else {
                    var matches=new List<Transform>();foreach(var t in frame.GetComponentsInChildren<Transform>(true))if(t.name==c.bone&&t!=frame)matches.Add(t);
                    if(matches.Count!=1||c.axis < -1||c.axis>2||(c.axis==-1&&c.kind!="scale"))throw new InvalidOperationException("Head bone/axis unavailable or ambiguous: "+c.name);
                    float lo=c.kind=="scale"?.25f:c.kind=="rotation"?-45:-.1f;float hi=c.kind=="scale"?2:c.kind=="rotation"?45:.1f;Finite(c.lower,lo,hi);Finite(c.upper,lo,hi);
                }
                if(c.upper<=c.lower)throw new InvalidOperationException("Invalid parameter bounds.");Finite(c.initial,c.lower,c.upper);Finite(c.step,1e-7f,c.upper-c.lower);Finite(c.maxStep,c.step,c.upper-c.lower);
                for(int axis=c.axis==-1?0:c.axis;axis<=(c.axis==-1?2:c.axis);axis++)if(!fields.Add(c.kind+":"+(c.kind=="face"?c.index.ToString():c.bone+":"+axis)))throw new InvalidOperationException("Overlapping control fields.");
            }
            foreach(var m in j.metrics) {
                if(!rs.ContainsKey(m.renderer)||m.axis<0||m.axis>2||m.sampleAxis<0||m.sampleAxis>2)throw new InvalidOperationException("Metric mesh/axis unavailable.");
                if(Array.IndexOf(new[]{"min","max","extent","center","mean","profile","ratio","extreme"},m.operation)<0||Array.IndexOf(new[]{"equal","minimum","maximum"},m.relation)<0)throw new InvalidOperationException("Unknown metric operation/relation.");
                HFIndices(m.indices,rs[m.renderer].sharedMesh.vertexCount,m.operation=="profile"||m.operation=="extreme");Finite(m.target,-10,10);Finite(m.sampleAt,-10,10);Finite(m.tolerance,1e-7f,1);
                if(m.operation=="ratio"){if(!rs.ContainsKey(m.referenceRenderer))throw new InvalidOperationException("Missing ratio reference.");HFIndices(m.referenceIndices,rs[m.referenceRenderer].sharedMesh.vertexCount,false);}
            }
            if(!rs.ContainsKey(j.fixedRenderer))throw new InvalidOperationException("Fixed neck mesh missing.");HFIndices(j.fixedNeckIndices,rs[j.fixedRenderer].sharedMesh.vertexCount,true);HFCompatibility();
        }
        private IEnumerator HeadFitCore(LiveMakerRequest q,ChaControl cha,HeadFitJob j,HeadFitReport report,Dictionary<string,SkinnedMeshRenderer> rs,Transform frame,float started) {
            var baseline=HFPoints(rs,frame);var fixedPoints=new Vector3[j.fixedNeckIndices.Length];for(int i=0;i<fixedPoints.Length;i++)fixedPoints[i]=baseline[j.fixedRenderer][j.fixedNeckIndices[i]];
            var x=new float[j.controls.Length];for(int i=0;i<x.Length;i++)x[i]=j.controls[i].initial;
            var history=new List<float>();float[] current=null;Dictionary<string,Vector3[]> finalPoints=null;
            for(int refinement=0;refinement<3;refinement++) {
                report.refinements=refinement;
                bool feasibility=refinement>0;report.toleranceFeasibilityUsed|=feasibility;
                if(Character(q)!=cha)throw new InvalidOperationException("Maker identity changed during head fit.");
                var neutral=(float[])x.Clone();for(int i=0;i<neutral.Length;i++)if(j.controls[i].kind!="face")neutral[i]=j.controls[i].kind=="scale"?1:0;
                HFApply(cha,j,neutral);for(int f=0;f<j.settleFrames;f++)yield return null;report.runtimeSamples++;
                var predictor=new HFPredictor(rs,frame,neutral);
                for(int k=0;k<x.Length;k++)if(j.controls[k].kind=="face") {
                    if(Time.realtimeSinceStartup-started>j.maxSeconds)throw new TimeoutException("Head-fit native sampling time limit reached.");
                    if(Character(q)!=cha)throw new InvalidOperationException("Maker identity changed during head fit.");
                    var c=j.controls[k];var sample=(float[])neutral.Clone();sample[k]=Mathf.Clamp(neutral[k]+c.step,c.lower,c.upper);if(sample[k]==neutral[k])sample[k]=Mathf.Max(c.lower,neutral[k]-c.step);
                    HFApply(cha,j,sample);for(int f=0;f<j.settleFrames;f++)yield return null;report.runtimeSamples++;
                    predictor.samples[k]=new HFLocalPose(predictor.transforms);predictor.sampleSteps[k]=sample[k]-neutral[k];
                }
                for(int iteration=0;iteration<j.maxIterations;iteration++) {
                    if(Time.realtimeSinceStartup-started>j.maxSeconds)break;
                    var pts=predictor.Predict(j,x);current=HFMetrics(j,pts);report.evaluations++;double cost=HFCost(j,current,feasibility);history.Add((float)cost);report.iterations++;
                    if(HFPass(j,current)&&HFNeck(j,pts,fixedPoints)<=j.neckTolerance)break;
                    int n=x.Length,m=current.Length;var jac=new double[m,n];
                    for(int k=0;k<n;k++) {
                        var c=j.controls[k];var trial=(float[])x.Clone();trial[k]=Mathf.Clamp(x[k]+c.step,c.lower,c.upper);if(trial[k]==x[k])trial[k]=Mathf.Max(c.lower,x[k]-c.step);float h=trial[k]-x[k];
                        var sample=HFMetrics(j,predictor.Predict(j,trial));report.evaluations++;
                        for(int row=0;row<m;row++)jac[row,k]=(HFFitError(j.metrics[row],sample[row],feasibility)-HFFitError(j.metrics[row],current[row],feasibility))/h*c.maxStep;
                    }
                    var normal=new double[n,n];var rhs=new double[n];
                    for(int a=0;a<n;a++){for(int row=0;row<m;row++)rhs[a]-=jac[row,a]*HFFitError(j.metrics[row],current[row],feasibility);for(int b=0;b<n;b++)for(int row=0;row<m;row++)normal[a,b]+=jac[row,a]*jac[row,b];normal[a,a]+=.01;}
                    var lower=new double[n];var upper=new double[n];
                    for(int k=0;k<n;k++){lower[k]=Math.Max(-1,(j.controls[k].lower-x[k])/j.controls[k].maxStep);upper[k]=Math.Min(1,(j.controls[k].upper-x[k])/j.controls[k].maxStep);}
                    var delta=HFSolveBox(normal,rhs,lower,upper);bool improved=false;
                    foreach(float damping in new[]{1f,.5f,.2f,.05f}) {
                        var trial=(float[])x.Clone();for(int k=0;k<n;k++)trial[k]=Mathf.Clamp(x[k]+(float)delta[k]*j.controls[k].maxStep*damping,j.controls[k].lower,j.controls[k].upper);
                        var trialPoints=predictor.Predict(j,trial);var values=HFMetrics(j,trialPoints);report.evaluations++;
                        if(HFCost(j,values,feasibility)<cost&&HFNeck(j,trialPoints,fixedPoints)<=j.neckTolerance){x=trial;improved=true;break;}
                    }
                    if(!improved)break;
                    yield return null;
                }
                if(Character(q)!=cha)throw new InvalidOperationException("Maker identity changed before final apply.");
                HFApply(cha,j,x);for(int f=0;f<j.settleFrames;f++)yield return null;report.runtimeSamples++;
                finalPoints=HFPoints(rs,frame);var predicted=predictor.Predict(j,x);report.finalPredictionMaxError=0;
                foreach(var item in finalPoints)for(int i=0;i<item.Value.Length;i++)report.finalPredictionMaxError=Mathf.Max(report.finalPredictionMaxError,Vector3.Distance(item.Value[i],predicted[item.Key][i]));
                current=HFMetrics(j,finalPoints);report.neckMaxDisplacement=HFNeck(j,finalPoints,fixedPoints);
                if(HFPass(j,current)&&report.neckMaxDisplacement<=j.neckTolerance)break;
                if(Time.realtimeSinceStartup-started>j.maxSeconds)break;
            }
            report.constraintsPassed=HFPass(j,current)&&report.neckMaxDisplacement<=j.neckTolerance;report.status=report.constraintsPassed?"CUT_INPUT_CONSTRAINTS_PASSED_PENDING_VISUAL":"BEST_CANDIDATE_CONSTRAINTS_NOT_MET";
            report.face=(float[])cha.chaFile.custom.face.shapeValueFace.Clone();report.values=x;report.abmx=HFBones(j,x);report.costHistory=history.ToArray();report.metrics=new HeadFitMetricResult[current.Length];
            for(int i=0;i<current.Length;i++){var m=j.metrics[i];report.metrics[i]=new HeadFitMetricResult{name=m.name,label=m.label,relation=m.relation,target=m.target,actual=current[i],error=current[i]-m.target,tolerance=m.tolerance,passed=Math.Abs(HFError(m,current[i]))<=1};}
            var folder=Path.GetDirectoryName(q.path);report.candidateCard=Path.Combine(folder,"head-fit-candidate.png");
            HFPortable(cha,report.abmx);report.headModifiersCoordinateIndependent=true;
            Save(new LiveMakerRequest{path=report.candidateCard,portrait=cha.chaFile.pngData==null||cha.chaFile.pngData.Length<8?"head":"preserve"},new LiveMakerResponse(),cha,MainCamera());
            report.completeHead=Path.Combine(folder,"head-fit-complete.json");HeadExport(new LiveMakerRequest{action="head-export",path=report.completeHead},new LiveMakerResponse(),cha);
        }
        private IEnumerator HeadFit(LiveMakerRequest q,LiveMakerResponse response,ChaControl cha) {
            var report=new HeadFitReport{jobPath=q.jobPath,status="ERROR",originalCoordinate=Convert.ToInt32(cha.fileStatus.coordinateType)};HeadFitJob job=null;var renderers=new Dictionary<string,SkinnedMeshRenderer>();Transform frame=null;float started=Time.realtimeSinceStartup;bool saved=false;var originalFace=(float[])cha.chaFile.custom.face.shapeValueFace.Clone();
            try {
                if(string.IsNullOrEmpty(q.path)||!Path.IsPathRooted(q.path)||!q.path.EndsWith(".json")||File.Exists(q.path)||!Directory.Exists(Path.GetDirectoryName(q.path)))throw new InvalidOperationException("New absolute output JSON required.");
                if(string.IsNullOrEmpty(q.jobPath)||!Path.IsPathRooted(q.jobPath)||!File.Exists(q.jobPath)||new FileInfo(q.jobPath).Length>1024*1024||Hash(File.ReadAllBytes(q.jobPath))!=q.jobSha256.ToUpperInvariant())throw new InvalidOperationException("Head-fit job changed or missing.");
                job=HeadFitJson.Read<HeadFitJob>(File.ReadAllText(q.jobPath));report.sourceLabel=job.sourceLabel;
                foreach(var t in cha.GetComponentsInChildren<Transform>(true))if(t.name=="cf_j_head"){if(frame!=null)throw new InvalidOperationException("Ambiguous head frame.");frame=t;}
                if(frame==null||cha.objHead==null||job.meshes==null)throw new InvalidOperationException("Head input unavailable: frame="+(frame!=null)+", head="+(cha.objHead!=null)+", meshes="+(job.meshes==null?-1:job.meshes.Length)+", controls="+(job.controls==null?-1:job.controls.Length)+", face="+(job.initialFace==null?-1:job.initialFace.Length));
                foreach(var spec in job.meshes){var found=new List<SkinnedMeshRenderer>();foreach(var r in cha.objHead.GetComponentsInChildren<SkinnedMeshRenderer>(true))if(r.name==spec.renderer)found.Add(r);if(found.Count!=1||found[0].sharedMesh.vertexCount!=spec.vertices||HFTopology(found[0].sharedMesh)!=spec.topologySha256.ToUpperInvariant())throw new InvalidOperationException("Native semantic profile topology differs: "+spec.renderer);renderers.Add(spec.renderer,found[0]);}
                HFValidate(job,cha,renderers,frame);
                report.beforeCard=Path.Combine(Path.GetDirectoryName(q.path),"head-fit-before.png");Save(new LiveMakerRequest{path=report.beforeCard,portrait=cha.chaFile.pngData==null||cha.chaFile.pngData.Length<8?"head":"preserve"},new LiveMakerResponse(),cha,MainCamera());saved=true;
            } catch(Exception e){report.message=e.ToString();}
            if(saved) {
                var routine=HeadFitCore(q,cha,job,report,renderers,frame,started);
                while(true){bool more=false;object current=null;try{more=routine.MoveNext();if(more)current=routine.Current;}catch(Exception e){report.status="ERROR";report.message=e.ToString();break;}if(!more)break;yield return current;}
                try{((IDisposable)routine).Dispose();Load(new LiveMakerRequest{path=report.beforeCard,expectedSha256=Hash(File.ReadAllBytes(report.beforeCard))},cha);}catch(Exception e){report.status="ERROR";report.message+="\nRestore failed: "+e;}
                for(int i=0;i<12;i++)yield return null;
                float end=Time.realtimeSinceStartup+20;while(cha!=null&&!cha.loadEnd&&Time.realtimeSinceStartup<end)yield return null;yield return new WaitForSecondsRealtime(.5f);
                if(cha!=null&&cha.loadEnd&&Convert.ToInt32(cha.fileStatus.coordinateType)!=report.originalCoordinate){cha.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)report.originalCoordinate);for(int i=0;i<12;i++)yield return null;end=Time.realtimeSinceStartup+20;while(cha!=null&&!cha.loadEnd&&Time.realtimeSinceStartup<end)yield return null;yield return new WaitForSecondsRealtime(.5f);}
                report.originalCardRestored=cha!=null&&cha.loadEnd&&string.IsNullOrEmpty(report.message);
                // Restoration succeeds independently of a solver error; verify the load state in that case too.
                if(cha!=null&&cha.loadEnd&&(report.message==null||!report.message.Contains("Restore failed:")))report.originalCardRestored=true;
                if(report.originalCardRestored){var restored=cha.chaFile.custom.face.shapeValueFace;for(int i=0;i<originalFace.Length;i++)if(Mathf.Abs(originalFace[i]-restored[i])>1e-6f)report.originalCardRestored=false;if(Convert.ToInt32(cha.fileStatus.coordinateType)!=report.originalCoordinate)report.originalCardRestored=false;}
                if(!report.originalCardRestored){report.status="ERROR";report.message+="\nOriginal face/coordinate restoration did not validate.";}
            }
            report.elapsedSeconds=Time.realtimeSinceStartup-started;
            try{var bytes=Encoding.UTF8.GetBytes(SerializeDto(report));WriteNew(q.path,bytes);response.outputPath=q.path;response.sha256=Hash(bytes);}catch(Exception e){response.message=e.ToString();}
            if(report.status=="ERROR")response.message=report.message??"Head fit failed; inspect result.";
        }
    }
}
