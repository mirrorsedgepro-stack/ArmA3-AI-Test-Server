// The bridge without Antistasi (build.py --generic): the command loop, the settings and the actions that
// need no Antistasi, for a mission of another game mode such as ALiVE. Packed as config.cpp.
class CfgPatches {
    class a3gm {
        name = "A3 Game Master bridge (server, generic)";
        units[] = {};
        weapons[] = {};
        requiredVersion = 2.0;
        requiredAddons[] = {};
        author = "ArmaA";
    };
};

class CfgFunctions {
    class A3GM {
        tag = "A3GM";
        class main {
            file = "\a3gm\functions";
            class tune { preInit = 1; };
            class init { postInit = 1; };
            class alive { postInit = 1; };
        };
    };
};
