using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Reflection;
using KossiDataCollection.KOPCUA;
using KossiDataCollection.KOPCUA.Backstage;
using Newtonsoft.Json;
Console.WriteLine(RuntimeInformation.FrameworkDescription+" "+RuntimeInformation.RuntimeIdentifier);
void Test(string name,Action action){
    Console.WriteLine("BEGIN "+name);
    try {action(); Console.WriteLine("PASS "+name);}
    catch(Exception ex){Console.WriteLine("FAIL "+name+" "+ex);Environment.ExitCode=1;}
}
Test("JSON",()=>{
    Console.WriteLine(typeof(JsonConvert).Assembly.FullName);
    var s=JsonConvert.SerializeObject(new[]{12,34});
    if(s!="[12,34]" || JsonConvert.DeserializeObject<int[]>(s)[1]!=34) throw new Exception(s);
});
Test("LOAD",()=>{
    var a=typeof(SubNodeId).Assembly;
    Console.WriteLine(a.FullName);
    foreach(var n in a.GetReferencedAssemblies()) Console.WriteLine(Assembly.Load(n).FullName);
});
Test("DATA",()=>{
    var d=new SubNodeId("offline",TypeCode.Int32,42);
    Console.WriteLine($"{d.Name} {d.Type} {d.Offset}");
    if(d.Name!="offline" || d.Type!=TypeCode.Int32 || d.Offset!=42) throw new Exception("Property mismatch");
});
Test("CLIENT",()=>RuntimeHelpers.RunClassConstructor(typeof(KOpcUaClient).TypeHandle));
