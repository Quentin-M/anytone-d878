// Usage: -postScript Xref.java <outfile> <addr>... : refs to each addr, with the containing function and its callers.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.Address;
import java.io.*;
import java.util.*;

public class Xref extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        try (PrintWriter w = new PrintWriter(new FileWriter(a[0]))) {
            for (int i = 1; i < a.length; i++) {
                Address t = toAddr(a[i]);
                w.printf("== %s%n", t);
                for (Reference r : getReferencesTo(t)) {
                    Function f = getFunctionContaining(r.getFromAddress());
                    w.printf("  from %s %s in %s%n", r.getFromAddress(), r.getReferenceType(), f == null ? "-" : f.getName() + "@" + f.getEntryPoint());
                }
                Function f = getFunctionAt(t);
                if (f != null) {
                    Set<Function> callers = f.getCallingFunctions(monitor);
                    for (Function c : callers) w.printf("  caller %s@%s%n", c.getName(), c.getEntryPoint());
                }
            }
        }
    }
}
