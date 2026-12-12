using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Text;

namespace KKChara.BepInEx
{
    // Unity 5.6 cannot deserialize nested DTOs from a byte-loaded sidecar.
    // This reader handles JSON values and only assigns public fields of the requested DTO.
    internal sealed class HeadFitJson
    {
        private readonly string text; private int cursor;
        private HeadFitJson(string value){text=value;}
        public static T Read<T>(string text) {
            var p=new HeadFitJson(text);var node=p.Value(0);p.Space();if(p.cursor!=text.Length)throw new FormatException("Trailing JSON content.");return (T)ConvertNode(node,typeof(T));
        }
        private void Space(){while(cursor<text.Length&&char.IsWhiteSpace(text[cursor]))cursor++;}
        private char Take(){if(cursor>=text.Length)throw new FormatException("Unexpected end of JSON.");return text[cursor++];}
        private string String(){if(Take()!='"')throw new FormatException("Expected string.");var b=new StringBuilder();while(true){char c=Take();if(c=='"')return b.ToString();if(c<32)throw new FormatException("Unescaped JSON control character.");if(c!='\\'){b.Append(c);continue;}c=Take();switch(c){case '"':case '\\':case '/':b.Append(c);break;case 'b':b.Append('\b');break;case 'f':b.Append('\f');break;case 'n':b.Append('\n');break;case 'r':b.Append('\r');break;case 't':b.Append('\t');break;case 'u':if(cursor+4>text.Length)throw new FormatException("Incomplete Unicode escape.");b.Append((char)int.Parse(text.Substring(cursor,4),NumberStyles.HexNumber,CultureInfo.InvariantCulture));cursor+=4;break;default:throw new FormatException("Invalid JSON escape.");}}}
        private object Value(int depth){
            if(depth>32)throw new FormatException("JSON nesting too deep.");Space();if(cursor>=text.Length)throw new FormatException("Missing JSON value.");char c=text[cursor];
            if(c=='"')return String();
            if(c=='{'){cursor++;var d=new Dictionary<string,object>();Space();if(cursor<text.Length&&text[cursor]=='}'){cursor++;return d;}while(true){Space();string key=String();Space();if(Take()!=':')throw new FormatException("Expected colon.");if(d.ContainsKey(key))throw new FormatException("Duplicate JSON key: "+key);d.Add(key,Value(depth+1));Space();c=Take();if(c=='}')return d;if(c!=',')throw new FormatException("Expected comma.");}}
            if(c=='['){cursor++;var list=new List<object>();Space();if(cursor<text.Length&&text[cursor]==']'){cursor++;return list;}while(true){list.Add(Value(depth+1));Space();c=Take();if(c==']')return list;if(c!=',')throw new FormatException("Expected comma.");}}
            foreach(string token in new[]{"true","false","null"})if(text.Substring(cursor).StartsWith(token,StringComparison.Ordinal)){cursor+=token.Length;return token=="null"?null:(object)(token=="true");}
            int start=cursor;while(cursor<text.Length&&"-+0123456789.eE".IndexOf(text[cursor])>=0)cursor++;double n;if(start==cursor||!double.TryParse(text.Substring(start,cursor-start),NumberStyles.Float,CultureInfo.InvariantCulture,out n)||double.IsNaN(n)||double.IsInfinity(n))throw new FormatException("Invalid JSON number.");return n;
        }
        private static object ConvertNode(object node,Type type){
            if(node==null){if(type.IsValueType)throw new FormatException("Null numeric field.");return null;}
            if(type==typeof(string)){if(!(node is string))throw new FormatException("Expected string field.");return node;}
            if(type==typeof(bool)){if(!(node is bool))throw new FormatException("Expected boolean field.");return node;}
            if(type==typeof(int)||type==typeof(float)||type==typeof(double)){if(!(node is double))throw new FormatException("Expected numeric field.");double n=(double)node;if(type==typeof(int)){if(n!=Math.Truncate(n)||n<int.MinValue||n>int.MaxValue)throw new FormatException("Invalid integer field.");return (int)n;}if(type==typeof(float)){float f=(float)n;if(float.IsInfinity(f))throw new FormatException("Float overflow.");return f;}return n;}
            if(type.IsArray){var values=node as List<object>;if(values==null)throw new FormatException("Expected array.");var result=Array.CreateInstance(type.GetElementType(),values.Count);for(int i=0;i<values.Count;i++)result.SetValue(ConvertNode(values[i],type.GetElementType()),i);return result;}
            var map=node as Dictionary<string,object>;if(map==null||type.Assembly!=typeof(HeadFitJson).Assembly)throw new FormatException("Unsupported DTO type.");var obj=Activator.CreateInstance(type);
            foreach(var pair in map){var field=type.GetField(pair.Key,BindingFlags.Instance|BindingFlags.Public);if(field==null)throw new FormatException("Unknown head-fit field: "+pair.Key);field.SetValue(obj,ConvertNode(pair.Value,field.FieldType));}return obj;
        }
    }
}
