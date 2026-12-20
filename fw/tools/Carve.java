// Carve functions at Thumb PUSH {..,LR} prologues inside [start,end) and decompile them.
// args: <startHex> <endHex> <outFile>
import ghidra.app.script.GhidraScript;
import ghidra.app.cmd.disassemble.ArmDisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import java.io.*;
import java.util.*;

public class Carve extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        long s = Long.parseLong(a[0], 16), e = Long.parseLong(a[1], 16);
        Memory mem = currentProgram.getMemory();
        Listing lst = currentProgram.getListing();
        List<Address> made = new ArrayList<>();
        for (long p = s; p < e; p += 2) {
            Address ad = sp.getAddress(p);
            int h = mem.getShort(ad) & 0xffff;
            boolean push16 = (h & 0xff00) == 0xb500;
            boolean push32 = h == 0xe92d && ((mem.getShort(sp.getAddress(p + 2)) & 0x4000) != 0);
            if (!push16 && !push32) continue;
            if (lst.getFunctionContaining(ad) != null && lst.getFunctionAt(ad) == null) {
                Function f = lst.getFunctionContaining(ad);
                if (f.getEntryPoint().getOffset() >= s) continue;
            }
            if (lst.getFunctionAt(ad) != null) { made.add(ad); continue; }
            ArmDisassembleCommand dc = new ArmDisassembleCommand(ad, null, true);
            dc.applyTo(currentProgram, monitor);
            CreateFunctionCmd cf = new CreateFunctionCmd(ad);
            if (cf.applyTo(currentProgram, monitor) && lst.getFunctionAt(ad) != null) made.add(ad);
        }
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        try (PrintWriter w = new PrintWriter(new FileWriter(a[2]))) {
            for (Address ad : made) {
                Function f = lst.getFunctionAt(ad);
                if (f == null) continue;
                w.println("// ==== FUNC " + ad.toString().replace("0x", "") + " " + f.getName() + " size=" + f.getBody().getNumAddresses());
                DecompileResults r = di.decompileFunction(f, 120, monitor);
                w.println(r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// decompile failed: " + r.getErrorMessage());
            }
        }
        println("carved " + made.size());
    }
}
