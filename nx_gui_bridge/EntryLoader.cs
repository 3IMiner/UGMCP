// Menu entry loader for NX MCP.
//
// NX loads every managed DLL from the application folder into its own load
// context whose AppBase is that folder. A button DLL cannot declare a
// reference to NxMcpGuiBridge.dll (it lives in startup\), and NX's ACTIONS
// token cannot pass a path or an argument either. So the tiny button DLLs
// are reference-free and call this loader, which reuses the already-loaded
// bridge assembly (or loads it from startup\) and invokes BridgeHost on the
// NX UI thread.
//
// Kept inside build.ps1 as an extra source file of each button DLL, so it
// never becomes a startup add-in on its own. C# 5 / .NET Framework only.

using System;
using System.IO;
using System.Reflection;

internal static class NxMcpEntryLoader
{
    private const string BridgeAssembly = "NxMcpGuiBridge.dll";
    private const string HostTypeName = "NxMcp.GuiBridge.BridgeHost";

    internal static void Invoke(string methodName)
    {
        if (string.IsNullOrEmpty(methodName))
        {
            throw new ArgumentNullException("methodName");
        }

        Assembly bridge = FindLoaded() ?? LoadFromStartup();
        Type host = bridge.GetType(HostTypeName, true);
        if (host == null)
        {
            throw new InvalidOperationException("BridgeHost type missing in " + bridge.Location);
        }
        MethodInfo method = host.GetMethod(methodName,
            BindingFlags.Public | BindingFlags.Static, null, Type.EmptyTypes, null);
        if (method == null)
        {
            throw new MissingMethodException(HostTypeName, methodName);
        }
        method.Invoke(null, null);
    }

    // The add-in is auto-loaded from startup\ and never unloaded (GetUnloadOption
    // = AtTermination). Reusing that exact assembly keeps one BridgeHost with
    // one set of static state; LoadFrom here would create a second copy whose
    // "Running" flag and descriptor would disagree with the live bridge.
    private static Assembly FindLoaded()
    {
        foreach (Assembly candidate in AppDomain.CurrentDomain.GetAssemblies())
        {
            string name = candidate.GetName().Name;
            if (string.Equals(name, "NxMcpGuiBridge", StringComparison.OrdinalIgnoreCase))
            {
                return candidate;
            }
        }
        return null;
    }

    private static Assembly LoadFromStartup()
    {
        string directory = Path.GetDirectoryName(typeof(NxMcpEntryLoader).Assembly.Location);
        if (string.IsNullOrEmpty(directory))
        {
            directory = AppDomain.CurrentDomain.BaseDirectory;
        }

        string parent = Directory.GetParent(directory).FullName;
        string candidate = Path.Combine(parent, "startup", BridgeAssembly);
        if (!File.Exists(candidate))
        {
            candidate = Path.Combine(directory, BridgeAssembly);
        }
        if (!File.Exists(candidate))
        {
            string nxRoot = Environment.GetEnvironmentVariable("UGII_BASE_DIR");
            if (string.IsNullOrEmpty(nxRoot))
            {
                throw new FileNotFoundException("Cannot locate " + BridgeAssembly, BridgeAssembly);
            }
            candidate = Path.Combine(nxRoot, "NXMCP", "startup", BridgeAssembly);
        }

        return Assembly.LoadFrom(candidate);
    }
}
