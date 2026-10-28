param([switch]$SmokeTest, [string]$ResumeState, [ValidateRange(0,63)][int]$InitialCase=0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$root = $PSScriptRoot
$info = Get-Content -LiteralPath (Join-Path $root 'playtest.json') -Raw | ConvertFrom-Json
$cases = Get-Content -LiteralPath (Join-Path $root 'fixtures/scenarios.json') -Raw | ConvertFrom-Json
if($ResumeState) {
    if(!(Test-Path -LiteralPath $ResumeState)){throw 'Resume snapshot is missing.'}
    $cases=@($cases)+[pscustomobject]@{name='Resume previous playtest';path=$ResumeState}
    $InitialCase=$cases.Count-1
}
$script:connection = $null
$script:reader = $null
$script:writer = $null
$script:ident = 0
$script:gameProcess = $null
function Call-Game([string]$Command, [hashtable]$Arguments = @{}) {
    $script:ident++
    $request = @{cmd=$Command; id=$script:ident}
    foreach ($key in $Arguments.Keys) { $request[$key]=$Arguments[$key] }
    $script:writer.WriteLine(($request | ConvertTo-Json -Compress))
    do {
        $line = $script:reader.ReadLine()
        if ($null -eq $line) { throw 'Game closed the debug connection.' }
        $reply = $line | ConvertFrom-Json
    } while ($reply.id -ne $script:ident)
    if (!$reply.ok) { throw $reply.error }
    return $reply
}
function Load-Case {
    $case=$cases[$select.SelectedIndex]
    $null=Call-Game 'pause'
    $statePath=if($case.path){$case.path}else{Join-Path $root ('fixtures/'+$case.file)}
    $null=Call-Game 'load_state' @{path=$statePath}
    $null=Call-Game 'oracle_world' @{width=-1}
    $null=Call-Game 'oracle_cheats' @{invulnerable=[int]$cheats.Checked;weak_enemies=[int]$cheats.Checked}
    $null=Call-Game 'step' @{count=1}
    do {Start-Sleep -Milliseconds 20;$run=Call-Game 'run_status'} while(!$run.paused)
    $status.Text='Ready and paused. Click Resume, then use the game window.'
}
$form=New-Object Windows.Forms.Form
$form.Text=$info.title+' - Playtest'
$form.ClientSize=New-Object Drawing.Size(510,400)
$form.StartPosition='CenterScreen'
$form.FormBorderStyle='FixedDialog'
$form.MaximizeBox=$false
$form.ShowInTaskbar=$true
$select=New-Object Windows.Forms.ComboBox
$select.SetBounds(15,15,480,30);$select.DropDownStyle='DropDownList'
foreach($case in $cases){$null=$select.Items.Add($case.name)}
$select.SelectedIndex=[Math]::Min($InitialCase,$cases.Count-1);$form.Controls.Add($select)
$cheats=New-Object Windows.Forms.CheckBox
$cheats.Text='Infinite health and weak enemies';$cheats.Checked=$true
$cheats.SetBounds(15,52,440,24);$form.Controls.Add($cheats)
$load=New-Object Windows.Forms.Button
$load.Text='Load selected setup';$load.SetBounds(15,85,165,30);$form.Controls.Add($load)
$resume=New-Object Windows.Forms.Button
$resume.Text='Resume';$resume.SetBounds(190,85,140,30);$form.Controls.Add($resume)
$pause=New-Object Windows.Forms.Button
$pause.Text='Pause';$pause.SetBounds(340,85,155,30);$form.Controls.Add($pause)
$instructions=New-Object Windows.Forms.Label
$instructions.SetBounds(15,125,480,90)
$instructions.Text="Walk across borders; resize the game window to reveal more world.`r`nEnter a house and leave; open and close the inventory menu.`r`nExpected: continuous terrain, active neighbors, responsive controls.`r`nArrows: move | Z: A | X: B | Enter: Start | Right Shift: Select`r`nEsc: settings | F5 / F8: save / load | Controller: normal game bindings"
$form.Controls.Add($instructions)
$notes=New-Object Windows.Forms.TextBox
$notes.Multiline=$true;$notes.SetBounds(15,220,480,65);$form.Controls.Add($notes)
foreach($label in @('Pass','Fail','Deferred')) {
    $button=New-Object Windows.Forms.Button
    $button.Text=$label;$button.Tag=$label
    $button.SetBounds((15+160*(@('Pass','Fail','Deferred').IndexOf($label))),295,150,30)
    $button.Add_Click({param($sender,$eventArgs)
        $record=@{time=[DateTime]::UtcNow.ToString('o');setup=$cases[$select.SelectedIndex].name;result=$sender.Tag;notes=$notes.Text}
        Add-Content -LiteralPath (Join-Path $root 'playtest-notes.jsonl') -Value ($record|ConvertTo-Json -Compress) -Encoding UTF8
        $status.Text='Observation saved locally.'
    });$form.Controls.Add($button)
}
$status=New-Object Windows.Forms.Label
$status.SetBounds(15,337,480,50);$status.Text='Starting game...';$form.Controls.Add($status)
$load.Add_Click({try{Load-Case}catch{$status.Text=$_.Exception.Message}})
$resume.Add_Click({try{$null=Call-Game 'continue';$status.Text='Running. Select the game window to play.'}catch{$status.Text=$_.Exception.Message}})
$pause.Add_Click({try{$null=Call-Game 'pause';$status.Text='Paused.'}catch{$status.Text=$_.Exception.Message}})
$cheats.Add_CheckedChanged({if($script:connection){$null=Call-Game 'oracle_cheats' @{invulnerable=[int]$cheats.Checked;weak_enemies=[int]$cheats.Checked}}})
$startGame={
    try {
        $profile=Join-Path $root $(if($SmokeTest){'profile-qa'}else{'profile'})
        $null=New-Item -ItemType Directory -Path $profile -ErrorAction SilentlyContinue
        $prefs=Join-Path $profile 'runtime_prefs.ini'
        if(!(Test-Path -LiteralPath $prefs)) {[IO.File]::WriteAllText($prefs,"video.fullscreen=0`naudio.volume_percent=100`n")}
        $listener=New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback,0)
        $listener.Start();$port=$listener.LocalEndpoint.Port;$listener.Stop()
        $start=New-Object Diagnostics.ProcessStartInfo
        $start.FileName=Join-Path $root $info.exe
        $start.WorkingDirectory=$profile;$start.UseShellExecute=$false;$start.CreateNoWindow=$true
        $start.Arguments='--boot-rom "'+(Join-Path $root 'cgb_boot.bin')+'"'
        foreach($key in @($start.EnvironmentVariables.Keys)) {
            if($key -like 'GBRECOMP_*' -or $key -like 'ORACLE_*' -or $key -eq 'SDL_AUDIODRIVER'){$start.EnvironmentVariables.Remove($key)}
        }
        $start.EnvironmentVariables['GBRECOMP_ROM_PATH']=Join-Path $root $info.rom
        $start.EnvironmentVariables['GBRECOMP_ASSET_DIR']=$root
        $start.EnvironmentVariables['GBRECOMP_STATE_DIR']=$profile
        $start.EnvironmentVariables['GBRECOMP_NO_LAUNCHER']='1'
        $start.EnvironmentVariables['GBRECOMP_DEBUG_PORT']=[string]$port
        $start.EnvironmentVariables['ORACLE_WIDESCREEN']='fit'
        if($SmokeTest){
            $start.EnvironmentVariables['GBRECOMP_WINDOW_HIDDEN']='1'
            $start.EnvironmentVariables['SDL_AUDIODRIVER']='dummy'
        }
        $script:gameProcess=[Diagnostics.Process]::Start($start)
        $deadline=[DateTime]::UtcNow.AddSeconds(45)
        do {
            try{$script:connection=New-Object Net.Sockets.TcpClient('127.0.0.1',$port)}catch{Start-Sleep -Milliseconds 100}
        } while(!$script:connection -and [DateTime]::UtcNow -lt $deadline -and !$script:gameProcess.HasExited)
        if(!$script:connection){throw 'Game startup failed. See profile logs.'}
        $stream=$script:connection.GetStream();$stream.ReadTimeout=30000
        $script:reader=New-Object IO.StreamReader($stream)
        $script:writer=New-Object IO.StreamWriter($stream);$script:writer.AutoFlush=$true
        $null=Call-Game 'window_size' @{width=1280;height=720}
        Load-Case
    }catch{$status.Text=$_.Exception.Message;if($SmokeTest){throw}}
}
$form.Add_Shown({& $startGame;if(!$SmokeTest){$form.Activate()}})
$form.Add_FormClosed({if($script:connection){$script:connection.Close()}})
if($SmokeTest){
    try {
        & $startGame
        for($index=0;$index -lt $cases.Count;$index++){
            $select.SelectedIndex=$index;Load-Case
            $world=Call-Game 'oracle_world'
            if(!$world.enabled -or !$world.live -or $world.width -ne 256 -or $world.failures){throw 'Seamless Fit did not start cleanly.'}
            $null=Call-Game 'screenshot' @{path=(Join-Path $root ('profile-qa/launcher-smoke-'+$index+'.png'));recompose=1}
            $world | ConvertTo-Json -Compress
        }
    } finally {
        if($script:connection){$null=Call-Game 'quit';$script:connection.Close()}
        if($script:gameProcess){$script:gameProcess.WaitForExit(15000) | Out-Null}
    }
    return
}
[Windows.Forms.Application]::Run($form)
