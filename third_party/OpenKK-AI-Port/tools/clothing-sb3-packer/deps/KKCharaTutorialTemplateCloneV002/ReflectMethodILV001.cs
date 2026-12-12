using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Reflection.Emit;

internal static class ReflectMethodILV001
{
    private static readonly Dictionary<short, OpCode> Opcodes = BuildOpcodes();

    private static Dictionary<short, OpCode> BuildOpcodes()
    {
        var result = new Dictionary<short, OpCode>();
        foreach (FieldInfo field in typeof(OpCodes).GetFields(BindingFlags.Public | BindingFlags.Static))
        {
            if (field.FieldType != typeof(OpCode)) continue;
            OpCode opcode = (OpCode)field.GetValue(null);
            result[opcode.Value] = opcode;
        }
        return result;
    }

    private static int ReadInt32(byte[] bytes, ref int index)
    {
        int value = BitConverter.ToInt32(bytes, index);
        index += 4;
        return value;
    }

    private static string ResolveToken(Module module, int token, OperandType operandType)
    {
        try
        {
            if (operandType == OperandType.InlineString) return "\"" + module.ResolveString(token) + "\"";
            MemberInfo member = module.ResolveMember(token);
            return member == null ? "token=0x" + token.ToString("X8") : member.ToString();
        }
        catch (Exception ex)
        {
            return "token=0x" + token.ToString("X8") + " unresolved=" + ex.GetType().Name;
        }
    }

    private static void Dump(MethodInfo method)
    {
        Console.WriteLine("METHOD " + method);
        MethodBody body = method.GetMethodBody();
        if (body == null)
        {
            Console.WriteLine("<no body>");
            return;
        }
        byte[] bytes = body.GetILAsByteArray();
        int index = 0;
        while (index < bytes.Length)
        {
            int offset = index;
            short value = bytes[index++];
            if (value == 0xFE) value = (short)(0xFE00 | bytes[index++]);
            OpCode opcode;
            if (!Opcodes.TryGetValue(value, out opcode)) throw new InvalidDataException("Unknown opcode " + value);
            string operand = String.Empty;
            switch (opcode.OperandType)
            {
                case OperandType.InlineNone:
                    break;
                case OperandType.ShortInlineI:
                case OperandType.ShortInlineVar:
                case OperandType.ShortInlineBrTarget:
                    operand = bytes[index++].ToString(CultureInfo.InvariantCulture);
                    break;
                case OperandType.InlineVar:
                    operand = BitConverter.ToUInt16(bytes, index).ToString(CultureInfo.InvariantCulture);
                    index += 2;
                    break;
                case OperandType.InlineI:
                case OperandType.InlineBrTarget:
                    operand = ReadInt32(bytes, ref index).ToString(CultureInfo.InvariantCulture);
                    break;
                case OperandType.InlineI8:
                    operand = BitConverter.ToInt64(bytes, index).ToString(CultureInfo.InvariantCulture);
                    index += 8;
                    break;
                case OperandType.ShortInlineR:
                    operand = BitConverter.ToSingle(bytes, index).ToString("R", CultureInfo.InvariantCulture);
                    index += 4;
                    break;
                case OperandType.InlineR:
                    operand = BitConverter.ToDouble(bytes, index).ToString("R", CultureInfo.InvariantCulture);
                    index += 8;
                    break;
                case OperandType.InlineField:
                case OperandType.InlineMethod:
                case OperandType.InlineSig:
                case OperandType.InlineString:
                case OperandType.InlineTok:
                case OperandType.InlineType:
                    operand = ResolveToken(method.Module, ReadInt32(bytes, ref index), opcode.OperandType);
                    break;
                case OperandType.InlineSwitch:
                    int count = ReadInt32(bytes, ref index);
                    int[] targets = new int[count];
                    for (int i = 0; i < count; i++) targets[i] = ReadInt32(bytes, ref index);
                    operand = "[" + String.Join(",", targets) + "]";
                    break;
                default:
                    throw new NotSupportedException(opcode.OperandType.ToString());
            }
            Console.WriteLine(offset.ToString("X4") + " " + opcode.Name + (operand.Length == 0 ? "" : " " + operand));
        }
    }

    private static int Main(string[] args)
    {
        if (args.Length < 3)
        {
            Console.Error.WriteLine("usage: ReflectMethodILV001 <assembly> <type> <method> [method...]");
            return 2;
        }
        string assemblyDir = Path.GetDirectoryName(Path.GetFullPath(args[0]));
        string toolDir = Directory.GetParent(assemblyDir).FullName;
        AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs eventArgs)
        {
            string file = new AssemblyName(eventArgs.Name).Name + ".dll";
            string inPlugin = Path.Combine(assemblyDir, file);
            if (File.Exists(inPlugin)) return Assembly.LoadFrom(inPlugin);
            string inTool = Path.Combine(toolDir, file);
            return File.Exists(inTool) ? Assembly.LoadFrom(inTool) : null;
        };
        Assembly assembly = Assembly.LoadFrom(args[0]);
        Type type = assembly.GetType(args[1], true);
        for (int i = 2; i < args.Length; i++)
        {
            foreach (MethodInfo method in type.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static))
                if (method.Name == args[i]) Dump(method);
        }
        return 0;
    }
}
