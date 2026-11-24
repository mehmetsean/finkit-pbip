using Microsoft.AnalysisServices.Tabular;

// usage: tmdlcheck <folder> [out-folder]
try
{
    var db = TmdlSerializer.DeserializeDatabaseFromFolder(args[0]);
    Console.WriteLine("tables: " + db.Model.Tables.Count);
    if (args.Length > 1)
    {
        TmdlSerializer.SerializeDatabaseToFolder(db, args[1]);
        Console.WriteLine("written: " + args[1]);
    }
    return 0;
}
catch (Exception ex)
{
    Console.Error.WriteLine("tmdlcheck failed: " + ex.Message);
    return 1;
}
