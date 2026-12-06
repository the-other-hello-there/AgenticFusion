param([switch]$SelfTest, [switch]$UiSmokeTest)
$ErrorActionPreference = 'Stop'
$repository = Split-Path -Parent $PSScriptRoot
$engine = Join-Path $PSScriptRoot 'autonomous_benchmark.py'
$startupError=$null
. (Join-Path $PSScriptRoot 'Model-Catalog.ps1')
try {
    . (Join-Path $PSScriptRoot 'Benchmark-Process.ps1')
    $python = Resolve-BenchmarkPython
}catch{$startupError=$_.Exception.Message}
if ($SelfTest) {
    if($startupError){throw $startupError}
    & $python.Executable -B (Join-Path $PSScriptRoot 'Test-AutonomousBenchmark.py')
    if ($LASTEXITCODE -ne 0) { throw 'Autonomous benchmark checks failed.' }
    return
}
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$script:Worker = $null
$script:Job = $null
$script:CancelFile = $null
$script:Closing = $false
$script:StdoutTask = $null
$script:StderrTask = $null
$script:RequestBase = $null
$script:Clock = New-Object Diagnostics.Stopwatch
$utf8 = New-Object Text.UTF8Encoding($false)
$form = New-Object Windows.Forms.Form
$form.Text = 'Agentic Fusion - autonomous benchmark'
$area=[Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$form.Size = New-Object Drawing.Size(([Math]::Min(1020,$area.Width-40)),([Math]::Min(880,$area.Height-40)))
$form.MinimumSize = New-Object Drawing.Size(640,480)
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object Drawing.Font('Segoe UI',10)
$form.AutoScroll = $true
$form.AutoScrollMinSize = New-Object Drawing.Size(990,1190)
function Label($text,$x,$y,$w,$h) {
    $c=New-Object Windows.Forms.Label;$c.Text=$text;$c.SetBounds($x,$y,$w,$h);$form.Controls.Add($c);return $c
}
function Box($text,$x,$y,$w,$h) {
    $c=New-Object Windows.Forms.TextBox;$c.Text=$text;$c.SetBounds($x,$y,$w,$h);$form.Controls.Add($c);return $c
}
function Button($text,$x,$y,$w,$h) {
    $c=New-Object Windows.Forms.Button;$c.Text=$text;$c.SetBounds($x,$y,$w,$h);$form.Controls.Add($c);return $c
}
Label 'Select tasks and settings, then press Start. Execution, timing, checks and reporting are automatic.' 20 16 960 40 | Out-Null
Label 'Uses the selected CLI account allowance. Work stays in an isolated benchmark project; outputs are retained.' 20 56 960 35 | Out-Null
Label 'Agent' 20 104 65 25 | Out-Null
$agent=New-Object Windows.Forms.ComboBox;$agent.DropDownStyle='DropDownList';$agent.Items.AddRange(@('Codex','Claude Code'));$agent.SelectedIndex=0;$agent.SetBounds(90,100,170,30);$form.Controls.Add($agent)
Label 'Model' 280 104 70 25 | Out-Null
$model=New-Object Windows.Forms.ComboBox;$model.DropDownStyle='DropDownList';$model.SetBounds(350,100,270,30);$form.Controls.Add($model)
$script:ModelSelections=@{}
$script:ModelAgent=$null
function Set-BenchmarkModels {
    if ($script:ModelAgent -and $model.SelectedItem) { $script:ModelSelections[$script:ModelAgent]=[string]$model.SelectedItem }
    $key=if($agent.SelectedIndex -eq 0){'codex'}else{'claude'}
    $choices=@(Get-BenchmarkModels -Agent $key)
    $model.BeginUpdate()
    try {
        $model.Items.Clear();$model.Items.AddRange([object[]]$choices)
        $selection=$script:ModelSelections[$key]
        $model.SelectedItem=if($selection -and $choices -contains $selection){$selection}else{'default'}
        $script:ModelAgent=$key
    } finally { $model.EndUpdate() }
}
$agent.Add_SelectedIndexChanged({Set-BenchmarkModels})
Set-BenchmarkModels
Label 'Effort' 640 104 70 25 | Out-Null
$effort=New-Object Windows.Forms.ComboBox;$effort.DropDownStyle='DropDownList';$effort.Items.AddRange(@('low','medium','high','xhigh','max'));$effort.SelectedItem='high';$effort.SetBounds(715,100,150,30);$form.Controls.Add($effort)
Label 'Tasks (stock tasks run in their listed order)' 20 148 700 25 | Out-Null
$tasks=New-Object Windows.Forms.CheckedListBox;$tasks.CheckOnClick=$true;$tasks.SetBounds(20,180,950,190);$form.Controls.Add($tasks)
$taskHeadings=@();$taskIds=@()
try {
    $guide=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Benchmarking.md'),[Text.Encoding]::UTF8)
    $taskHeadings=@([regex]::Matches($guide,'(?m)^### (B[1-9]\d*)[^\r\n]*'))
    $taskIds=@($taskHeadings|ForEach-Object{$_.Groups[1].Value})
    if(($taskIds -join ',') -ne ((1..$taskIds.Count|ForEach-Object{'B'+$_}) -join ',')){throw 'Benchmark guide must define consecutive tasks in order.'}
}catch{$startupError=$_.Exception.Message}
foreach($heading in $taskHeadings){[void]$tasks.Items.Add($heading.Value.Substring(4),$true)}
Label 'Slicer' 20 383 80 25 | Out-Null
$slicer=New-Object Windows.Forms.ComboBox;$slicer.DropDownStyle='DropDownList';$slicer.DisplayMember='label';$slicer.SetBounds(105,380,680,30);$form.Controls.Add($slicer)
$refreshSlicers=Button 'Refresh detection' 800 378 170 34
function Set-BenchmarkSlicers {
    $selected=if($slicer.SelectedItem){$slicer.SelectedItem.id}else{$null}
    $slicer.Items.Clear();[void]$slicer.Items.Add([pscustomobject]@{id='';label='Select an accessible detected slicer (required for B10/B11)'})
    try {
        if($UiSmokeTest){$found=@([pscustomobject]@{id='fixture-slicer';name='Offline UI fixture';executable=$python.Executable;version='test'})}
        else {
            $scriptPath=Join-Path $PSScriptRoot 'benchmark_slicing.py'
            $info=New-BenchmarkProcessInfo -Python $python -Arguments @('-B',$scriptPath,'--list-accessible') -WorkingDirectory $repository
            $child=New-Object Diagnostics.Process;$child.StartInfo=$info
            try{[void]$child.Start();$read=$child.StandardOutput.ReadToEndAsync();$errors=$child.StandardError.ReadToEndAsync()
                if(-not $child.WaitForExit(45000)){ $child.Kill();throw 'Slicer detection timed out.' }
                if($child.ExitCode -ne 0){throw $errors.GetAwaiter().GetResult()}
                $found=@(($read.GetAwaiter().GetResult()|ConvertFrom-Json).applications)
            }finally{$child.Dispose()}
        }
        foreach($app in $found){
            $record=[pscustomobject]@{id=[string]$app.id;executable=[string]$app.executable;label=([string]$app.name+' '+[string]$app.version+' â€” '+[string]$app.executable)}
            [void]$slicer.Items.Add($record)
        }
        $slicer.SelectedIndex=0
        for($i=1;$i -lt $slicer.Items.Count;$i++){if($slicer.Items[$i].id -eq $selected){$slicer.SelectedIndex=$i}}
        if($UiSmokeTest){$slicer.SelectedIndex=1}
    }catch{$slicer.SelectedIndex=0;$slicer.Items[0]=[pscustomobject]@{id='';label=('Detection unavailable: '+$_.Exception.Message)}}
}
$refreshSlicers.Add_Click({Set-BenchmarkSlicers})
if(-not $startupError){Set-BenchmarkSlicers}
Label 'Slice setup' 20 425 90 25 | Out-Null
$sliceSetup=New-Object Windows.Forms.ComboBox;$sliceSetup.DropDownStyle='DropDownList';$sliceSetup.Items.AddRange(@('Configured slicer profiles; generic where unconfigured','Generic offline fixture','Explicit profile recipe JSON'));$sliceSetup.SelectedIndex=0;$sliceSetup.SetBounds(115,422,855,30);$form.Controls.Add($sliceSetup)
Label 'Recipe (only for explicit recipe mode)' 20 467 330 25 | Out-Null
$sliceRecipe=Box '' 350 464 620 30
Label 'Additional tasks (one prompt per line; custom engineering acceptance is reported as unverified)' 20 509 950 25 | Out-Null
$custom=Box '' 20 537 950 65;$custom.Multiline=$true;$custom.ScrollBars='Vertical'
Label 'Per-task timeout (minutes)' 20 619 270 28 | Out-Null
$timeout=New-Object Windows.Forms.NumericUpDown;$timeout.Minimum=1;$timeout.Maximum=120;$timeout.Value=15;$timeout.SetBounds(300,615,100,30);$form.Controls.Add($timeout)
$start=Button 'Start benchmark' 660 615 185 38
$cancel=Button 'Stop' 855 615 115 38;$cancel.Enabled=$false
$progress=New-Object Windows.Forms.ProgressBar;$progress.Minimum=0;$progress.Maximum=100;$progress.SetBounds(20,670,950,28);$form.Controls.Add($progress)
$status=Label 'Ready. Select a detected slicer for slicing tasks. Saves stay in For Benchmarking.' 20 708 950 45
$output=Box '' 20 765 950 245;$output.Multiline=$true;$output.ReadOnly=$true;$output.ScrollBars='Both'
$resultTabs=New-Object Windows.Forms.TabControl;$resultTabs.SetBounds(20,765,950,245);$form.Controls.Add($resultTabs)
$reportTab=New-Object Windows.Forms.TabPage;$reportTab.Text='Report';[void]$resultTabs.TabPages.Add($reportTab)
$layerTab=New-Object Windows.Forms.TabPage;$layerTab.Text='Toolpath layers';[void]$resultTabs.TabPages.Add($layerTab)
$form.Controls.Remove($output);$reportTab.Controls.Add($output);$output.Dock='Fill'
$layerControls=New-Object Windows.Forms.Panel;$layerControls.Dock='Bottom';$layerControls.Height=42;$layerTab.Controls.Add($layerControls)
$layerSelector=New-Object Windows.Forms.NumericUpDown;$layerSelector.Minimum=1;$layerSelector.Maximum=1;$layerSelector.Enabled=$false;$layerSelector.SetBounds(8,8,90,28);$layerControls.Controls.Add($layerSelector)
$layerInfo=New-Object Windows.Forms.Label;$layerInfo.Text='No verified toolpath artifact loaded.';$layerInfo.SetBounds(110,10,790,28);$layerControls.Controls.Add($layerInfo)
$layerPicture=New-Object Windows.Forms.PictureBox;$layerPicture.Dock='Fill';$layerPicture.SizeMode='Zoom';$layerPicture.BackColor=[Drawing.Color]::White;$layerTab.Controls.Add($layerPicture);$layerPicture.BringToFront()
$script:LayerData=$null
$script:CleanupEngine=Join-Path $PSScriptRoot 'benchmark_cleanup.py'
function Clear-BenchmarkLayers([string]$message='No verified toolpath artifact loaded.') {
    $script:LayerData=$null;$layerSelector.Enabled=$false;$layerInfo.Text=$message
    $previous=$layerPicture.Image;$layerPicture.Image=$null;if($previous){$previous.Dispose()}
}
function Render-BenchmarkLayer {
    if(-not $script:LayerData){return}
    $index=[int]$layerSelector.Value-1;$layer=$script:LayerData.layers[$index];$box=$script:LayerData.layers[0].bounds_mm
    $width=[Math]::Max(500,$layerPicture.ClientSize.Width);$height=[Math]::Max(160,$layerPicture.ClientSize.Height)
    $bitmap=New-Object Drawing.Bitmap($width,$height);$graphics=[Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([Drawing.Color]::White);$graphics.SmoothingMode='AntiAlias'
        $scale=[Math]::Min(($width-40)/[Math]::Max(.1,($box[2]-$box[0])),($height-30)/[Math]::Max(.1,($box[3]-$box[1])))
        foreach($segment in $layer.segments){
            $color=if([string]$segment[4] -match 'surface|solid'){[Drawing.Color]::DarkOrange}elseif([string]$segment[4] -match 'infill'){[Drawing.Color]::ForestGreen}else{[Drawing.Color]::SteelBlue}
            $pen=New-Object Drawing.Pen($color,1.2)
            try{$graphics.DrawLine($pen,[single](20+($segment[0]-$box[0])*$scale),[single]($height-15-($segment[1]-$box[1])*$scale),[single](20+($segment[2]-$box[0])*$scale),[single]($height-15-($segment[3]-$box[1])*$scale))}finally{$pen.Dispose()}
        }
    }finally{$graphics.Dispose()}
    $previous=$layerPicture.Image;$layerPicture.Image=$bitmap;if($previous){$previous.Dispose()}
    $layerInfo.Text='Layer '+($index+1)+'/'+$script:LayerData.layer_count+' | Z '+$layer.z_mm+' mm | Height '+$layer.height_mm+' mm | Actual extrusion; physical validation separate'
}
function Load-BenchmarkLayers($final) {
    Clear-BenchmarkLayers
    $relative='slicing/toolpaths.json';$path=Join-Path $script:Job $relative
    if(-not (Test-Path -LiteralPath $path -PathType Leaf)){return}
    $expected=$final.artifacts.PSObject.Properties[$relative]
    if(-not $expected -or $expected.Value -ne (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash){$layerInfo.Text='Toolpath artifact hash is unavailable or changed.';return}
    $script:LayerData=Read-SharedJson $path
    if(-not $script:LayerData.layers.Count){$script:LayerData=$null;return}
    $layerSelector.Maximum=$script:LayerData.layers.Count;$layerSelector.Value=1;$layerSelector.Enabled=$true;Render-BenchmarkLayer
}
$layerSelector.Add_ValueChanged({Render-BenchmarkLayer});$layerTab.Add_Enter({Render-BenchmarkLayer})
$openOutput=Button 'Open output folder' 785 1022 185 32;$openOutput.Enabled=$false
$reviewCleanup=Button 'Review benchmark files' 20 1070 235 36
$deleteCleanup=Button 'Delete listed benchmark files' 275 1070 290 36;$deleteCleanup.Enabled=$false
$cleanupNotice=Label 'Cleanup affects the listed For Benchmarking files only. Unsaved edits must be resolved before deletion.' 20 1120 950 45
$script:CleanupTicket=$null;$script:Operation='benchmark'
$openOutput.Add_Click({if(-not $script:Worker -and $script:Job -and (Test-Path -LiteralPath $script:Job -PathType Container)){Start-Process explorer.exe -ArgumentList (Native-Argument $script:Job)|Out-Null}})
function Start-Parameters {
    $selected=New-Object Collections.Generic.List[object]
    for($i=0;$i -lt $tasks.Items.Count;$i++){if($tasks.GetItemChecked($i)){$selected.Add($taskIds[$i])}}
    foreach($line in ($custom.Text -split '\r?\n')){if($line.Trim()){$selected.Add(@{prompt=$line.Trim()})}}
    if($selected.Count -eq 0){throw 'Select a task or enter an additional task.'}
    if(-not $model.SelectedItem -or -not $model.Items.Contains($model.SelectedItem)){throw 'Select a model.'}
    $parameters=@{agent=$(if($agent.SelectedIndex -eq 0){'codex'}else{'claude'});model=[string]$model.SelectedItem;effort=[string]$effort.SelectedItem;tasks=@($selected.ToArray());task_timeout_seconds=([int]$timeout.Value*60)}
    if(@($selected.ToArray()|Where-Object{$_ -in @('B10','B11')}).Count){
        if(-not $slicer.SelectedItem -or -not $slicer.SelectedItem.id){throw 'Select an accessible slicer from the dropdown.'}
        $mode=@('configured','generic_fixture','recipe')[$sliceSetup.SelectedIndex]
        if($mode -eq 'recipe' -and -not $sliceRecipe.Text.Trim()){throw 'Specify the exported profile recipe JSON path.'}
        $parameters.slicing=@{slicer_id=[string]$slicer.SelectedItem.id;executable=[string]$slicer.SelectedItem.executable;profile_mode=$mode;recipe=$sliceRecipe.Text.Trim()}
    }
    return $parameters
}
function Read-SharedJson([string]$path) {
    $stream=[IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    $reader=New-Object IO.StreamReader($stream,[Text.Encoding]::UTF8)
    try{return ($reader.ReadToEnd()|ConvertFrom-Json)}finally{$reader.Dispose()}
}
function Start-Cleanup([string]$action) {
    try {
        if($script:Worker){throw 'Wait for the active operation to finish.'}
        if($action -eq 'delete' -and -not $script:CleanupTicket){throw 'Review the current benchmark files first.'}
        $arguments=@('-B',$script:CleanupEngine,'--action',$action)
        if($action -eq 'delete'){$arguments+=@('--ticket',[string]$script:CleanupTicket.ticket,'--expected-sha256',[string]$script:CleanupTicket.sha256)}
        $info=New-BenchmarkProcessInfo -Python $python -Arguments $arguments -WorkingDirectory $repository
        $script:Worker=New-Object Diagnostics.Process;$script:Worker.StartInfo=$info
        if(-not $script:Worker.Start()){throw 'Cleanup process did not start.'};$script:Operation='cleanup-'+$action
        $script:StdoutTask=$script:Worker.StandardOutput.ReadToEndAsync();$script:StderrTask=$script:Worker.StandardError.ReadToEndAsync()
        foreach($control in @($agent,$model,$effort,$tasks,$custom,$timeout,$start,$slicer,$sliceSetup,$sliceRecipe,$refreshSlicers,$reviewCleanup,$deleteCleanup)){$control.Enabled=$false}
        $cancel.Enabled=$false;$openOutput.Enabled=$false;$status.Text=if($action -eq 'preview'){'Reading benchmark cleanup inventory...'}else{'Deleting the reviewed benchmark files...'}
    }catch{$status.Text=$_.Exception.Message;if($script:Worker){try{$running=-not $script:Worker.HasExited}catch{$running=$false};if(-not $running){$script:Worker.Dispose();$script:Worker=$null}}}
}
$reviewCleanup.Add_Click({Start-Cleanup 'preview'})
$deleteCleanup.Add_Click({Start-Cleanup 'delete'})
function Start-Benchmark {
    param([string]$ResultsDirectory = (Join-Path $PSScriptRoot 'For Benchmarking'))
    try {
        if($script:Worker){throw 'A benchmark is already running in this window.'}
        $parameters=Start-Parameters
        $script:Operation='benchmark';$script:CleanupTicket=$null;$deleteCleanup.Enabled=$false
        $script:StdoutTask=$null;$script:StderrTask=$null
        $id=[guid]::NewGuid().ToString('N')
        $results=$ResultsDirectory;$requests=Join-Path $results '.requests'
        [IO.Directory]::CreateDirectory($requests)|Out-Null
        $config=Join-Path $requests ($id+'.json')
        $script:RequestBase=Join-Path $requests $id
        [IO.File]::WriteAllText($config,($parameters|ConvertTo-Json -Depth 12),$utf8)
        $script:Job=Join-Path $results $id
        $script:CancelFile=Join-Path $requests ($id+'.cancel')
        $arguments=@($engine,'--config',$config,'--output',$script:Job,'--cancel-file',$script:CancelFile)
        $info=New-BenchmarkProcessInfo -Python $python -Arguments $arguments -WorkingDirectory $repository
        [IO.File]::WriteAllText(($script:RequestBase+'.launch.json'),(@{executable=$info.FileName;arguments=$info.Arguments;python=$python.Version;output=$script:Job}|ConvertTo-Json),$utf8)
        $script:Worker=New-Object Diagnostics.Process;$script:Worker.StartInfo=$info
        if(-not $script:Worker.Start()){throw 'Coordinator did not start.'}
        Clear-BenchmarkLayers 'Waiting for this run to produce verified toolpaths.'
        $script:StdoutTask=$script:Worker.StandardOutput.ReadToEndAsync()
        $script:StderrTask=$script:Worker.StandardError.ReadToEndAsync()
        foreach($control in @($agent,$model,$effort,$tasks,$custom,$timeout,$start,$slicer,$sliceSetup,$sliceRecipe,$refreshSlicers,$reviewCleanup)){$control.Enabled=$false}
        $cancel.Enabled=$true;$openOutput.Enabled=$false;$progress.Value=0;$script:Clock.Restart()
        $status.ForeColor=[Drawing.SystemColors]::ControlText
        $status.Text='Starting coordinator';$output.Text='Output: '+$script:Job
        if(-not $UiSmokeTest){$form.ScrollControlIntoView($progress)}
    }catch{
        $status.Text='Start failed: '+$_.Exception.Message;$output.Text=$_.Exception.ToString()
        if($script:Worker -and -not $script:StdoutTask){$script:Worker.Dispose();$script:Worker=$null}
    }
}
$start.Add_Click({Start-Benchmark})
function Request-Stop {
    if($script:Worker -and -not $script:Worker.HasExited){[IO.File]::WriteAllText($script:CancelFile,'cancel',$utf8);$status.Text='Stopping. In-flight CAD work will be preserved.'}
}
$cancel.Add_Click({Request-Stop})
$timer=New-Object Windows.Forms.Timer;$timer.Interval=250
function Update-Benchmark {
    if(-not $script:Worker){return}
    if($script:Operation -like 'cleanup-*'){
        if(-not $script:Worker.HasExited){return}
        try {
            $data=$script:StdoutTask.GetAwaiter().GetResult()|ConvertFrom-Json
            if($script:Worker.ExitCode -ne 0 -or $data.status -eq 'blocked'){throw ([string]$data.error)}
            if($data.status -eq 'preview'){
                $script:CleanupTicket=$data
                $output.Text='Deletion inventory: '+$data.local_files+' local files and '+$data.cloud_files+' Fusion files.'+"`r`n"+$data.local_root+"`r`n`r`n"
                foreach($folder in $data.registered_folders){$output.Text+='Fusion folder: '+$folder.project_name+'/For Benchmarking ['+$folder.folder_id+']'+"`r`n"}
                foreach($file in $data.cloud.files){$output.Text+='Fusion: '+$file.name+' ['+$file.id+']'+"`r`n"}
                foreach($document in $data.cloud.open_documents){if($document.modified){$output.Text+='UNSAVED EDITS: '+$document.name+' â€” resolve before deletion.'+"`r`n"}}
                foreach($file in $data.local){$output.Text+='Local: '+$file.path+"`r`n"}
                $status.Text='Review this list, then use Delete listed benchmark files to remove these files.'
            }else{
                $script:CleanupTicket=$null;$output.Text=($data|ConvertTo-Json -Depth 12);$status.Text='Benchmark cleanup: '+$data.status
                if($data.local_deleted){Clear-BenchmarkLayers 'Benchmark artifacts were deleted.';$openOutput.Enabled=$false}
            }
        }catch{$script:CleanupTicket=$null;$status.Text='Cleanup blocked: '+$_.Exception.Message;$output.Text=$script:StderrTask.GetAwaiter().GetResult()}
        finally{
            $script:Worker.Dispose();$script:Worker=$null;$script:StdoutTask=$null;$script:StderrTask=$null
            foreach($control in @($agent,$model,$effort,$tasks,$custom,$timeout,$start,$slicer,$sliceSetup,$sliceRecipe,$refreshSlicers,$reviewCleanup)){$control.Enabled=$true}
            $deleteCleanup.Enabled=($null -ne $script:CleanupTicket -and -not @($script:CleanupTicket.cloud.open_documents|Where-Object{$_.modified}).Count -and -not @($script:CleanupTicket.cloud.files|Where-Object{$_.complete -eq $false}).Count)
            if($script:Closing){$form.Close()}
        }
        return
    }
    $path=Join-Path $script:Job 'progress.json'
    if(Test-Path -LiteralPath $path){
        try{
            $state=Read-SharedJson $path
            $progress.Value=[Math]::Min(100,[int](100*$state.completed/[Math]::Max(1,$state.total)))
            $status.Text=$state.message+' ('+$state.completed+'/'+$state.total+') - '+[int]$script:Clock.Elapsed.TotalSeconds+' s'
        }catch{} # Atomic replacement can briefly race a poll; read the next tick.
    }
    if($script:Worker.HasExited){
        $script:Clock.Stop();$cancel.Enabled=$false
        $stdout=$script:StdoutTask.GetAwaiter().GetResult()
        $stderr=$script:StderrTask.GetAwaiter().GetResult()
        $logError=$null
        try {
            [IO.File]::WriteAllText(($script:RequestBase+'.stdout.txt'),$stdout,$utf8)
            [IO.File]::WriteAllText(($script:RequestBase+'.stderr.txt'),$stderr,$utf8)
        }catch{$logError='Launch logs could not be saved: '+$_.Exception.Message}
        $report=Join-Path $script:Job 'report.md'
        if(Test-Path -LiteralPath $report){
            $output.Text=([IO.File]::ReadAllText($report,$utf8) -replace '\r?\n',"`r`n")+"`r`nOutput folder: "+$script:Job;$openOutput.Enabled=$true
            $finalPath=Join-Path $script:Job 'report.json'
            try {
                $final=Read-SharedJson $finalPath
                $isCompleted=$final.status -in @('completed','completed_with_unverified_criteria','completed_with_recovery_required')
                $isBlocked=$final.status -in @('blocked','failed')
                if($final.schema -ne 1 -or $final.run_id -ne (Split-Path -Leaf $script:Job) -or -not $final.finished_utc -or
                   (-not $isCompleted -and -not $isBlocked) -or ($isCompleted -and $script:Worker.ExitCode -ne 0) -or
                   ($isBlocked -and $script:Worker.ExitCode -ne 2) -or
                   $final.report_markdown_sha256 -ne (Get-FileHash -LiteralPath $report -Algorithm SHA256).Hash){throw 'The final machine/human reports or process outcome do not agree.'}
                $status.Text=$final.status+' | Accuracy: '+$final.accuracy.passed+'/'+$final.accuracy.required+' confirmed | Coverage: '+$final.accuracy.verification_coverage_percent+'% | Elapsed: '+$final.elapsed_seconds+' s'
                $status.ForeColor=if($final.status -eq 'completed'){[Drawing.Color]::DarkGreen}elseif($isCompleted){[Drawing.Color]::DarkOrange}else{[Drawing.Color]::Firebrick}
                Load-BenchmarkLayers $final
            }catch{$status.Text='Incomplete coordinator output';$status.ForeColor=[Drawing.Color]::Firebrick;$output.Text='Finalization failed: '+$_.Exception.Message+"`r`n"+$stderr+"`r`nDraft report (unverified):`r`n"+$output.Text}
        }
        else{$output.Text='Coordinator failed: '+$stderr+"`r`nInputs and launch logs: "+$script:RequestBase;$status.Text='Failed before a complete report was available.'}
        if($logError){$output.Text+="`r`n"+$logError}
        $script:Worker.Dispose();$script:Worker=$null
        $script:StdoutTask=$null;$script:StderrTask=$null
        foreach($control in @($agent,$model,$effort,$tasks,$custom,$timeout,$start,$slicer,$sliceSetup,$sliceRecipe,$refreshSlicers,$reviewCleanup)){$control.Enabled=$true}
        if(-not $UiSmokeTest){$form.ScrollControlIntoView($status)}
        if($script:Closing){$form.Close()}
    }
}
$timer.Add_Tick({Update-Benchmark})
$form.Add_FormClosing({param($sender,$event)
    if($script:Worker -and -not $script:Worker.HasExited){$event.Cancel=$true;$script:Closing=$true;if($script:Operation -eq 'benchmark'){Request-Stop}else{$status.Text='Finishing the requested cleanup before closing.'}}
})
if($UiSmokeTest){
    if($startupError){throw $startupError}
    $parameters=Start-Parameters
    if($parameters.tasks.Count -ne $taskIds.Count -or $parameters.agent -ne 'codex' -or $parameters.effort -ne 'high'){throw 'Start parameter bindings failed.'}
    $custom.Text='Inspect a test feature'
    if((Start-Parameters).tasks.Count -ne ($taskIds.Count+1)){throw 'Custom task binding failed.'}
    if($form.Visible){throw 'Smoke test must not display or take focus.'}
    $smokeRoot=Join-Path $repository ('.completion-guard/ui-fixtures/benchmark '+[char]0x03bb+' spaces '+[guid]::NewGuid().ToString('N'))
    [IO.Directory]::CreateDirectory($smokeRoot)|Out-Null
    $engine=Join-Path $smokeRoot 'coordinator fixture.py'
    [IO.File]::WriteAllText($engine,@'
import argparse,hashlib,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--config');p.add_argument('--output');p.add_argument('--cancel-file');a=p.parse_args()
c=json.loads(Path(a.config).read_text(encoding='utf-8-sig'))
if c['agent']=='claude':assert c['model']=='sonnet' and c['effort']=='medium' and c['tasks']==['B8','B9']
else:assert c['agent']=='codex' and c['model']=='default'
first=c['tasks'][0]
if isinstance(first,dict) and first.get('prompt')=='Cancel fixture':
    deadline=time.monotonic()+5
    while not Path(a.cancel_file).exists() and time.monotonic()<deadline:time.sleep(.02)
    assert Path(a.cancel_file).exists(),'Stop did not reach the child'
print('fixture output '*10000);print('fixture error '*10000,file=sys.stderr)
r=Path(a.output);r.mkdir();(r/'report.md').write_text('GUI child process and parameters verified')
(r/'report.json').write_text(json.dumps(dict(schema=1,run_id=r.name,status='completed',finished_utc=datetime.now(timezone.utc).isoformat(),
    accuracy=dict(passed=0,required=len(c['tasks']),verification_coverage_percent=0),elapsed_seconds=0,
    report_markdown_sha256=hashlib.sha256((r/'report.md').read_bytes()).hexdigest())))
if isinstance(first,dict) and first.get('prompt')=='Incomplete fixture':
    (r/'report.json').write_text(json.dumps(dict(schema=1,run_id=r.name,status='running')))
    print('Injected report-finalization failure',file=sys.stderr);raise SystemExit(2)
(r/'progress.json').write_text(json.dumps(dict(completed=len(c['tasks']),total=len(c['tasks']),message='fixture finished')))
'@,$utf8)
    try {
        Start-Benchmark -ResultsDirectory (Join-Path $PSScriptRoot 'For Benchmarking/.ui-check')
        if(-not $script:Worker){throw $status.Text}
        if(-not $script:Worker.WaitForExit(15000)){throw 'Actual GUI child launch timed out.'}
        $childError=$script:StderrTask.GetAwaiter().GetResult()
        if($script:Worker.ExitCode -ne 0){throw $childError}
        $fixtureReport=Join-Path $script:Job 'report.md'
        if(-not (Test-Path -LiteralPath $fixtureReport) -or [IO.File]::ReadAllText($fixtureReport) -ne 'GUI child process and parameters verified'){throw 'Actual Start did not produce the expected child output.'}
        Update-Benchmark
        if($script:Worker -or -not $start.Enabled -or -not $openOutput.Enabled -or $cancel.Enabled){throw 'Finished-run UI state did not reset.'}
        if($output.Text -notmatch 'GUI child process and parameters verified' -or $progress.Value -ne 100){throw 'Finished child progress/report did not reach the UI.'}
        if(-not (Test-Path -LiteralPath ($script:RequestBase+'.stderr.txt'))){throw 'Child launch diagnostics were not retained.'}
        if((Get-Item -LiteralPath ($script:RequestBase+'.stderr.txt')).Length -lt 100000){throw 'Large child stderr was not drained and retained.'}
        Write-Output ('Actual GUI Start child launch passed; evidence: '+$script:Job)

        # Exercise the other agent and a selected drawing-only task list through Start.
        if($model.DropDownStyle -ne 'DropDownList'){throw 'Model must be a noneditable dropdown.'}
        $agent.SelectedIndex=1;$model.SelectedItem='sonnet';$effort.SelectedItem='medium';$custom.Text=''
        for($i=0;$i -lt $tasks.Items.Count;$i++){$tasks.SetItemChecked($i,$i -in @(7,8))}
        Start-Benchmark -ResultsDirectory (Join-Path $PSScriptRoot 'For Benchmarking/.ui-check')
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Claude/drawing start bindings did not finish.'}
        if($script:Worker.ExitCode -ne 0){throw $script:StderrTask.GetAwaiter().GetResult()}
        Update-Benchmark
        Write-Output 'Actual GUI Claude/model/effort/drawing selection passed.'

        $agent.SelectedIndex=0;$model.SelectedItem='default';$effort.SelectedItem='high';$custom.Text='Cancel fixture'
        $agent.SelectedIndex=1
        if([string]$model.SelectedItem -ne 'sonnet'){throw 'Changing agents lost the previous model selection.'}
        $agent.SelectedIndex=0
        if($model.Items.Count -gt 1){
            $model.SelectedIndex=1
            if((Start-Parameters).model -cne [string]$model.SelectedItem){throw 'Exact cached model ID did not bind.'}
            $model.SelectedItem='default'
        }
        for($i=0;$i -lt $tasks.Items.Count;$i++){$tasks.SetItemChecked($i,$false)}
        Start-Benchmark -ResultsDirectory (Join-Path $PSScriptRoot 'For Benchmarking/.ui-check')
        Request-Stop
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Stop did not complete the fixture child.'}
        if($script:Worker.ExitCode -ne 0){throw $script:StderrTask.GetAwaiter().GetResult()}
        Update-Benchmark
        if(-not (Test-Path -LiteralPath $script:CancelFile)){throw 'Cancellation checkpoint was not retained.'}
        Write-Output 'Actual GUI Stop reached the owned child and retained its output.'

        $custom.Text='Incomplete fixture'
        Start-Benchmark -ResultsDirectory (Join-Path $PSScriptRoot 'For Benchmarking/.ui-check')
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Incomplete-output fixture did not finish.'}
        Update-Benchmark
        if($status.Text -ne 'Incomplete coordinator output' -or $output.Text -notmatch 'Injected report-finalization failure'){throw 'A partial report was incorrectly presented as a completed result.'}
        Write-Output 'Actual GUI rejected incomplete final reports and retained diagnostics.'

        # Exercise the embedded layer view with hash-bound synthetic toolpaths.
        $layerPath=Join-Path $script:Job 'slicing/toolpaths.json';[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($layerPath))|Out-Null
        $layerFixture=@{layer_count=2;layers=@(
            @{z_mm=.2;height_mm=.2;bounds_mm=@(0,0,10,10);segments=@(@(0,0,10,0,'outer wall',$null),@(10,0,10,10,'outer wall',$null))},
            @{z_mm=.4;height_mm=.2;bounds_mm=@(0,0,10,10);segments=@(,@(0,0,10,10,'internal solid infill',$null))})}
        [IO.File]::WriteAllText($layerPath,($layerFixture|ConvertTo-Json -Depth 9),$utf8)
        $layerReport=@{artifacts=@{'slicing/toolpaths.json'=(Get-FileHash -LiteralPath $layerPath -Algorithm SHA256).Hash}}|ConvertTo-Json|ConvertFrom-Json
        Load-BenchmarkLayers $layerReport
        if(-not $layerSelector.Enabled -or -not $layerPicture.Image){throw 'Embedded layer preview was not rendered.'}
        $layerSelector.Value=2
        if($layerInfo.Text -notmatch 'Layer 2/2' -or $layerInfo.Text -notmatch '0.4 mm'){throw 'Layer selection did not show the measured layer.'}
        if($form.Visible){throw 'Layer preview opened a window.'}
        Write-Output 'Embedded hash-bound toolpath layers rendered inside the hidden benchmark UI.'

        # Only a deterministic fixture handles cleanup tests: never real CAD/deletion.
        $script:CleanupEngine=Join-Path $smokeRoot 'cleanup fixture.py'
        [IO.File]::WriteAllText($script:CleanupEngine,@'
import argparse,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--action');p.add_argument('--ticket');p.add_argument('--expected-sha256');a=p.parse_args()
if a.action=='preview':
 print(json.dumps(dict(status='preview',ticket='fixture inventory with spaces',sha256='fixture-hash',local_files=1,cloud_files=1,local_root='For Benchmarking',registered_folders=[],local=[dict(path='run/report.json')],cloud=dict(files=[dict(id='fixture-file',name='Fixture design')],open_documents=[]))))
else:
 assert a.ticket=='fixture inventory with spaces' and a.expected_sha256=='fixture-hash'
 print(json.dumps(dict(status='deleted',local_deleted=True,cloud=dict(status='deleted',deleted=['fixture-file']))))
'@,$utf8)
        $script:CleanupTicket=$null
        Start-Cleanup 'delete'
        if($script:Worker -or $status.Text -notmatch 'Review'){throw 'Cleanup started without a reviewed inventory.'}
        Start-Cleanup 'preview'
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Cleanup inventory fixture did not finish.'}
        Update-Benchmark
        if(-not $deleteCleanup.Enabled -or $output.Text -notmatch 'Fixture design'){throw 'Cleanup did not expose the concrete deletion inventory.'}
        Start-Cleanup 'delete'
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Explicit cleanup fixture did not finish.'}
        Update-Benchmark
        if($script:CleanupTicket -or $layerSelector.Enabled -or $status.Text -notmatch 'deleted'){throw 'Cleanup did not clear the stale selection/preview.'}
        Write-Output 'Actual hidden UI cleanup preview/delete bindings and exact inventory arguments passed; no files/CAD deleted.'

        for($i=0;$i -lt $tasks.Items.Count;$i++){$tasks.SetItemChecked($i,$true)}
        $custom.Text='Inspect a test feature'

        # Launch the real coordinator through the same Start path. Only its CLI preflight
        # is replaced; it is guaranteed to stop before model inference or application work.
        $engine=Join-Path $smokeRoot 'blocked coordinator.py'
        $fixture="import sys`nsys.path.insert(0,"+($PSScriptRoot|ConvertTo-Json -Compress)+")`n"+@'
from agent_driver import AgentDriver,AgentBlocked
def initialize(self,*args,**kwargs):
    self.active_unknown=False
def blocked(self):
    raise AgentBlocked('Maintenance startup check: live agent execution disabled.')
AgentDriver.__init__=initialize
AgentDriver.preflight=blocked
from autonomous_benchmark import main
raise SystemExit(main())
'@
        [IO.File]::WriteAllText($engine,$fixture,$utf8)
        $previousJob=$script:Job
        Start-Benchmark -ResultsDirectory (Join-Path $PSScriptRoot 'For Benchmarking/.ui-check')
        if(-not $script:Worker -or -not $script:Worker.WaitForExit(15000)){throw 'Real coordinator startup check did not finish.'}
        if($script:Worker.ExitCode -ne 2){throw ('Expected a blocked coordinator: '+$script:StderrTask.GetAwaiter().GetResult())}
        Update-Benchmark
        $actualReport=Read-SharedJson (Join-Path $script:Job 'report.json')
        if($script:Job -eq $previousJob -or $actualReport.status -ne 'blocked' -or $actualReport.error -notmatch 'live agent execution disabled'){throw 'Real coordinator did not return the precise isolated blocker.'}
        if($actualReport.tasks.Count -ne ($taskIds.Count+1) -or $actualReport.accuracy.passed -ne 0 -or $output.Text -notmatch 'Confirmed accuracy:'){throw 'Actual blocked report/accuracy was not displayed.'}
        if($form.Visible){throw 'Maintenance check displayed a live window.'}
        if($status.Text -notmatch 'Accuracy: 0/'){throw 'Final accuracy summary was not displayed.'}
        $bitmap=New-Object Drawing.Bitmap($form.Width,$form.Height)
        try {
            $form.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(0,0,$form.Width,$form.Height)))
            # A hidden parent's WM_PRINT skips its invisible children. Render each
            # real control separately, without showing or activating the form.
            $left=[int](($form.Width-$form.ClientSize.Width)/2)
            $top=$form.Height-$form.ClientSize.Height-$left
            foreach($control in $form.Controls){
                $control.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(($control.Left+$left),($control.Top+$top),$control.Width,$control.Height)))
            }
            $bitmap.Save((Join-Path $repository '.completion-guard/benchmark-ui.png'),[Drawing.Imaging.ImageFormat]::Png)
        }finally{$bitmap.Dispose()}
        if($form.Visible){throw 'Off-screen rendering displayed a live window.'}
        Write-Output ('Actual GUI Start-to-coordinator blocked report passed; evidence: '+$script:Job)
    } finally {
        if($script:Worker){$script:Worker.Dispose();$script:Worker=$null}
        # Fixture source, immutable requests, logs and reports remain in ignored evidence.
    }
    Write-Output 'Autonomous UI initialized: task list, model, effort, agent, Start, progress and output; no applications/models launched.'
}else{
    if($startupError){$start.Enabled=$false;$status.Text='Setup blocked';$output.Text=$startupError+"`r`nCorrect the prerequisite and reopen the launcher."}
    $timer.Start();[void]$form.ShowDialog()
}
$timer.Stop();$timer.Dispose();$form.Dispose()
