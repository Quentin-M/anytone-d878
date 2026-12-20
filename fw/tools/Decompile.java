// Decompile every function with the flash block read-only, so literal-pool words show as constants. Also writes functions.txt next to it (address, name, size, callers).
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import java.io.*;

public class Decompile extends GhidraScript {
    @Override
    public void run() throws Exception {
        String out = getScriptArgs()[0];
        for (MemoryBlock b : currentProgram.getMemory().getBlocks()) {
            println("block " + b.getName() + " " + b.getStart() + "-" + b.getEnd() + " w=" + b.isWrite() + " init=" + b.isInitialized());
            if (b.getStart().getOffset() == 0x08004000L) { b.setWrite(false); b.setExecute(true); b.setRead(true); }
        }
        DecompInterface ifc = new DecompInterface();
        DecompileOptions opt = new DecompileOptions();
        ifc.setOptions(opt);
        ifc.openProgram(currentProgram);
        int n = 0, bad = 0;
        try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
            for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
                DecompileResults r = ifc.decompileFunction(f, 90, monitor);
                w.printf("%n// ==== FUNC %s %s%n", f.getEntryPoint(), f.getName());
                if (r != null && r.decompileCompleted()) { w.print(r.getDecompiledFunction().getC()); n++; }
                else { w.println("// decompile failed"); bad++; }
            }
        }
        try (PrintWriter w = new PrintWriter(new FileWriter(new File(new File(out).getParentFile(), "functions.txt")))) {
            for (Function f : currentProgram.getFunctionManager().getFunctions(true))
                w.printf("%s\t%s\t%d\tcallers=%d%n", f.getEntryPoint(), f.getName(), f.getBody().getNumAddresses(), f.getCallingFunctions(monitor).size());
        }
        println("decompiled " + n + " failed " + bad);
    }
}
