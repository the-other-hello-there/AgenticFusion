function Get-BenchmarkModels {
    param([ValidateSet('codex','claude')][string]$Agent, [string]$CodexHome)
    $models = [Collections.Generic.List[string]]::new()
    $models.Add('default')
    if ($Agent -eq 'claude') {
        # Stable CLI aliases resolve through the selected account/provider.
        # https://code.claude.com/docs/en/model-config
        foreach ($id in @('opus','sonnet','haiku')) { $models.Add($id) }
    } else {
        if (-not $CodexHome) {
            $CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
        }
        $cache = Join-Path $CodexHome 'models_cache.json'
        try {
            if ((Test-Path -LiteralPath $cache -PathType Leaf) -and (Get-Item -LiteralPath $cache).Length -le 4MB) {
                $metadata = [IO.File]::ReadAllText($cache) | ConvertFrom-Json
                foreach ($entry in @($metadata.models)) {
                    $id = [string]$entry.slug
                    if ($entry.visibility -eq 'list' -and $id -cmatch '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$' -and -not $models.Contains($id)) {
                        $models.Add($id)
                    }
                }
            }
        } catch { } # A missing/corrupt native cache leaves the account-default choice.
    }
    return $models.ToArray()
}
