class CfgPatches {
    class a3gm {
        name = "A3 Game Master bridge (server)";
        units[] = {};
        weapons[] = {};
        requiredVersion = 2.0;
        requiredAddons[] = {"A3A_maps"};   // fn_respoint: disabledTowns below must load after Antistasi's map table
        author = "ArmaA";
    };
};

class CfgFunctions {
    class A3GM {
        tag = "A3GM";
        class main {
            file = "\a3gm\functions";
            class tune { preInit = 1; };
            class modfix { preInit = 1; };
            class init { postInit = 1; };
            class alive { postInit = 1; };
            class night { postInit = 1; };
            class strike { postInit = 1; };
            class gift { postInit = 1; };
            class respoint { preInit = 1; };
            class roofsite { postInit = 1; };
            class weathercycle { postInit = 1; };
            class zheli { postInit = 1; };
            class boss { postInit = 1; };
            class townlife { postInit = 1; };
            class autoload { postInit = 1; };
            class nightscale { postInit = 1; };
        };
    };
};

// fn_respoint: Studenoye is a resource point, not a town
class A3A {
    class mapInfo {
        class chernarusredux {
            disabledTowns[] = {"vill_Studenoye"};
        };
    };
};
