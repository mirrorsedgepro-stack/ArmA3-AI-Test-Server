// Test fixture, never shipped: gives any mission the command queue of test/mission/init.sqf,
// so test/bed.py also works while another mission runs (profiles antistasi, live, inspect).
class CfgPatches {
    class chrt_q {
        units[] = {};
        weapons[] = {};
        requiredVersion = 2.18;
        requiredAddons[] = {"A3_Functions_F"};
    };
};
class CfgFunctions {
    class chrt {
        class q {
            file = "\chrt_q";
            class init {
                postInit = 1;
            };
        };
    };
};
