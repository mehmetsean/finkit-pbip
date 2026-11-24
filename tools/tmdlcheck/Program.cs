using Microsoft.AnalysisServices.Tabular;

// usage: tmdlcheck <folder> [out-folder]
var folder = args[0];
var db = TmdlSerializer.DeserializeDatabaseFromFolder(folder);
Console.WriteLine("tables: " + db.Model.Tables.Count);
if (args.Length > 1)
{
    TmdlSerializer.SerializeDatabaseToFolder(db, args[1]);
    Console.WriteLine("written: " + args[1]);
}
