[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_startup_booster.svg" alt="" align="absmiddle" width="36" height="36"> Startup Booster

<img src="../media/startup_booster.jpg" align="right"
     alt="GT Startup Booster GUI">

<p>This script helps decrease the time Maya takes to load before becoming fully functional.</p>

<p><b>How It works: </b>
<br>Not all plugins are used every time Maya is opened, but they are usually still loaded during startup. This causes the startup time to be quite slow.
<br>This script aims to fix that, by helping you skip the heavy plugins while still having easy access to them.</p>

<p>1st: Optimize.
<br>2nd: Create Shelf Buttons.
<br>3rd: Enjoy faster startups.</p>

<p><b>Plugin List: </b>
<br>This is a list of common plugins that are usually automatically loaded by default.
<br>Plugin File: Name of the file used by the plugin.
<br>Auto Load: Is this plugin automatically loading?
<br>Installed: Is the plugin installed?
<br>Control: General name of the plugin.</p>

<p><b>"Shelf Button" and "Auto Load" Buttons: </b>
<br>Shelf Button: Creates a Shelf Button (under the current shelf) to load the plugin and give you feedback on its current state.
<br>Auto Load: Toggles the Auto Load function of the plugin.<br>(same as "Auto Load" in the plugin manager)</p>

<p><b>Custom Shelf Button: </b>
<br>This script couldn't account for every heavy 3rd party plug-in.This shouldn't be an issue as you can manually add any plugin.
<br>Just manually deactivate your third party plugin by going to "Windows > Settings/Preferences > Plug-in Manager"
<br>Then create a custom load button using the textField that says "Other Plugins"</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
