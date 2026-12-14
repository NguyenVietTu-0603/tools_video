export type Workflow =
  | 'transition_video'
  | 'single_video'
  | 'batch_video'
  | 'ai_video'
  | 'youtube_production'
  | 'image'

export type VideoMode =
  | 'text_to_video'
  | 'image_to_video'
  | 'start_end_to_video'
  | 'edit_start_end_to_video'

export type FrameSpec = {
  mode: 'keep' | 'generate'
  paths: string[]
  prompt: string
}

export type Shot = {
  start: FrameSpec
  end: FrameSpec
  video_prompt: string
  reference_suggestions: {
    name: string
    description: string
    search_queries: string[]
  }[]
  model: string
  run_id: string
  status: string
}

export type Job = {
  shot_count: number
  shots: Shot[]
  duration: string
  aspect: string
  resolution: string
  model: string
  output_dir: string
  status: string
  current_step: string
  log: string[]
  run_id: string
  video_mode: VideoMode
}

export type Project = {
  id: string
  name: string
  folder: string
  workflow: Workflow
  created: string
  status: string
  shot_count: number
  video_mode?: VideoMode
  previewUrl?: string
  previewKind?: 'video' | 'image'
}

export type ProductionStageId =
  | 'setup'
  | 'concept'
  | 'script'
  | 'reference_analysis'
  | 'visual_bible'
  | 'scene_shot_planning'
  | 'storyboard'
  | 'asset_preparation'
  | 'video_generation'
  | 'voice_audio'
  | 'subtitle_timeline'
  | 'export'

export type ProductionStageStatus =
  | 'not_started'
  | 'processing'
  | 'waiting_approval'
  | 'approved'
  | 'failed'
  | 'needs_revision'

export type ProductionReference = {
  id: string
  name: string
  path: string
}

export type ProductionConcept = {
  id: string
  title: string
  core_idea: string
  angle: string
  key_message: string
  viewer_appeal: string
  storytelling_style: string
  content_structure: string
  estimated_duration: string
  reason: string
}

export type ProductionConceptRun = {
  id: string
  created_at: string
  source_inputs_hash: string
  concepts: ProductionConcept[]
}

export type ProductionScriptSection = {
  id: string
  title: string
  kind: string
  narration: string
  objective: string
  word_count: number
  estimated_reading_seconds: number
  content_notes: string
  order: number
}

export type ProductionScriptVersion = {
  id: string
  number: number
  created_at: string
  source: 'ai' | 'manual'
  note: string
  concept_id: string | null
  section_id: string | null
  section_ids: string[]
}

export type ProductionScriptSummary = {
  total_words: number
  estimated_seconds: number
  estimated_minutes: number
  target_seconds: number | null
  recommendation: 'unknown' | 'too_long' | 'too_short' | 'close'
  is_estimate: boolean
}

export type ProductionScriptEditOperation =
  | 'rewrite'
  | 'expand'
  | 'shorten'
  | 'tone'
  | 'engage'
  | 'natural'
  | 'audience'
  | 'add_information'
  | 'remove_unnecessary'
  | 'custom'

export type ProductionInputs = {
  topic: string
  script_description: string
  language: string
  target_audience: string
  platform: string
  target_duration: string
  aspect_ratio: string
  storytelling_style: string
  tone: string
  additional_requirements: string
  reference_images: ProductionReference[]
}

export type ProductionReferenceCategory = {
  observable: string[]
  inferred: string[]
  recommendations: string[]
}

export type ProductionReferenceAnalysis = {
  summary: string
  character: ProductionReferenceCategory
  environment: ProductionReferenceCategory
  visual_style: ProductionReferenceCategory
  narrative_illustration: ProductionReferenceCategory
}

export type ProductionM3Version<T> = {
  id: string
  number: number
  created_at: string
  source?: 'ai' | 'manual' | 'restore'
  note?: string
  result?: T
  content?: T
  source_fingerprint?: string
  source_analysis_ids?: Record<string, string>
  priorities?: Record<string, string[]>
  usage?: {
    prompt_token_count?: number
    candidates_token_count?: number
    total_token_count?: number
  }
}

export type ProductionM3ReferenceAsset = {
  id: string
  active: boolean
  metadata: {
    name?: string
    path: string
    mime_type?: string
    size_bytes?: number
    width?: number
    height?: number
    modified_ns?: number
  }
  status: string
  stale: boolean
  analysis_versions: ProductionM3Version<ProductionReferenceAnalysis>[]
  current_analysis_id: string | null
  error?: string | null
}

export type ProductionCharacter = {
  id: string
  name: string
  role: string
  appearance: string
  body_proportions: string
  face: string
  wardrobe: string
  colors: string[]
  recognition_features: string
  expressions: string
  art_style: string
  image_prompt: string
  negative_prompt: string
  reference_image_ids: string[]
  approved: boolean
}

export type ProductionEnvironment = {
  id: string
  name: string
  description: string
  environment_type: string
  space: string
  architecture: string
  terrain: string
  objects: string[]
  lighting: string
  colors: string[]
  time_of_day: string
  visual_style: string
  environment_prompt: string
  reference_image_ids: string[]
  approved: boolean
}

export type ProductionVisualStyle = {
  overall_art_direction: string
  art_style: string
  color_palette: string[]
  lighting: string
  composition: string
  camera_language: string
  texture: string
  rendering_style: string
  character_rendering_rules: string
  environment_rendering_rules: string
  emotional_expression: string
  visual_storytelling: string
  negative_prompt: string
  consistency_rules: string[]
  master_visual_prompt: string
}

export type ProductionM3Bible = {
  status: ProductionStageStatus | 'not_started'
  versions: ProductionM3Version<Record<string, unknown>>[]
  current_version_id: string | null
  approved_version_id: string | null
  current: ProductionM3Version<Record<string, unknown>> | null
  error?: string | null
}

export type ProductionM3State = {
  status: string
  images: Record<string, ProductionM3ReferenceAsset>
  priorities: Record<'character' | 'environment' | 'visual_style', string[]>
  synthesis_status: string
  synthesis_versions: ProductionM3Version<Record<string, unknown>>[]
  current_synthesis_id: string | null
  approved_synthesis_id: string | null
  bibles: {
    characters: ProductionM3Bible
    environments: ProductionM3Bible
    visual_style: ProductionM3Bible
  }
}

export type ProductionShot = {
  id: string
  order: number
  scene_id: string
  script_section_id: string | null
  script_excerpt: string
  title: string
  description: string
  action: string
  character_ids: string[]
  environment_ids: string[]
  reference_ids: string[]
  environment: string
  camera_angle: string
  camera_movement: string
  composition: string
  emotion: string
  duration_seconds: number
  image_prompt: string
  video_prompt: string
  status: string
  versions: { id: string; created_at: string; source: string; note: string }[]
  current_version_id: string | null
}

export type ProductionScene = {
  id: string
  order: number
  title: string
  summary: string
  script_section_id: string | null
  shots: ProductionShot[]
}

export type ProductionStageBlock = {
  status: ProductionStageStatus | 'not_started'
  versions: Record<string, unknown>[]
  current_version_id: string | null
  approved_version_id: string | null
  error: string | null
}

export type ProductionM4State = ProductionStageBlock & {
  scenes: ProductionScene[]
  generation_status: string
  last_generation_error: string | null
  approved_scenes_id: string | null
  scenes_versions: Record<string, unknown>[]
}

export type ProductionM7State = ProductionStageBlock & {
  shots: Record<string, ProductionVideoBlock>
  concurrency: number
  model: string
  settings: Record<string, unknown>
}

export type ProductionM5State = ProductionStageBlock & {
  shots: Record<string, ProductionShotMedia>
  image_model: string
  image_settings: Record<string, unknown>
}

export type ProductionM6State = ProductionStageBlock & {
  shots: Record<string, ProductionAssetBlock>
}

export type ProductionVoiceSegment = {
  id: string
  order: number
  section_id: string | null
  label: string
  text: string
  status: string
  error?: string | null
  current_version_id: string | null
  versions: {
    id: string
    created_at: string
    number: number
    path: string
    duration_seconds?: number | null
    metadata?: Record<string, unknown>
  }[]
}

export type ProductionAudioAsset = {
  id: string
  name: string
  path: string
  added_at?: string
}

export type ProductionM8State = ProductionStageBlock & {
  voice_id: string
  voice_name: string
  model_id: string
  settings: Record<string, number>
  segments: ProductionVoiceSegment[]
  music: ProductionAudioAsset[]
  sfx: ProductionAudioAsset[]
}

export type ProductionTimelineItem = {
  id: string
  kind: string
  title?: string
  label?: string
  path?: string
  shot_id?: string
  start_seconds: number
  end_seconds: number
  duration_seconds: number
}

export type ProductionTimelineTrack = {
  id: string
  kind: string
  name: string
  items: ProductionTimelineItem[]
}

export type ProductionSubtitle = {
  index: number
  start_seconds: number
  end_seconds: number
  text: string
}

export type ProductionM9State = ProductionStageBlock & {
  timeline: { tracks: ProductionTimelineTrack[]; duration_seconds: number }
  subtitles: ProductionSubtitle[]
  subtitle_source: string
}

export type ProductionExportEntry = {
  id: string
  created_at: string
  destination: string
  manifest: { files?: string[]; [key: string]: unknown }
}

export type ProductionM10State = ProductionStageBlock & {
  exports: ProductionExportEntry[]
  last_export: ProductionExportEntry | null
}

export type ProductionShotMedia = {
  status?: string
  error?: string | null
  versions: {
    id: string
    created_at: string
    number: number
    source: string
    path: string
    prompt: string
    metadata: Record<string, unknown>
  }[]
  current_version_id: string | null
  approved_version_id: string | null
}

export type ProductionAssetBlock = {
  start_frame: { source: string; path: string; version_id?: string; confirmed?: boolean } | null
  end_frame: { source: string; path: string; version_id?: string; confirmed?: boolean } | null
  character_refs: { id: string; path: string }[]
  environment_refs: { id: string; path: string }[]
  final_prompt: string
  model: string
  duration_seconds: number | null
  status: string
  checks: string[]
  versions: { id: string; created_at: string; data: Record<string, unknown> }[]
}

export type ProductionVideoBlock = {
  status: string
  run_id: string
  provider_job_id: string
  idempotency: string
  output_path: string
  model: string
  duration_seconds: number | null
  prompt: string
  error: string | null
  attempts: number
  versions: {
    id: string
    created_at: string
    output_path: string
    run_id: string
    model?: string
    duration_seconds?: number | null
    prompt?: string
  }[]
  cost: number | null
  started_at: string | null
  finished_at: string | null
}

export type ProductionProjectState = {
  schema_version: number
  project_id: string
  project_name: string
  created_at: string
  updated_at: string
  current_stage: ProductionStageId
  overall_status: string
  stage_status: Record<ProductionStageId, ProductionStageStatus>
  m2_status: string
  concept_runs: ProductionConceptRun[]
  current_inputs_hash: string
  selected_concept_id: string | null
  selected_concept: ProductionConcept | null
  script: {
    current_version_id: string | null
    target_duration: string
  }
  script_versions: ProductionScriptVersion[]
  script_sections: ProductionScriptSection[]
  script_summary: ProductionScriptSummary
  m3: ProductionM3State
  m4: ProductionM4State
  m5: ProductionM5State
  m6: ProductionM6State
  m7: ProductionM7State
  m8: ProductionM8State
  m9: ProductionM9State
  m10: ProductionM10State
  m4_summary: {
    scene_count: number
    shot_count: number
    total_duration: number
    approved: boolean
  }
  inputs: ProductionInputs
}

export type OutputFile = {
  name: string
  path: string
  kind: 'video' | 'image'
  url: string
}

export type Catalog = {
  models: string[]
  labels: string[]
  rules: Record<string, unknown>[]
}

export type Snapshot = {
  projects: Project[]
  currentProject: Project | null
  job: Job | null
  production: ProductionProjectState | null
  outputs: OutputFile[]
  catalog: Catalog
  activeRuns?: (number | null)[]
}

export type ConnectionState = {
  state: 'unknown' | 'connected' | 'unavailable' | 'disconnected' | 'error'
  message: string
}

export type SettingsState = {
  serverUrl: string
  clientKeyConfigured: boolean
}

export type Idea = {
  id: string
  title: string
  hook?: string
  synopsis?: string
  script?: string
  visual_style?: string
}

export type StoryboardShot = {
  summary?: string
  action?: string
  camera?: string
  location?: string
  start_frame_prompt?: string
  end_frame_prompt?: string
  video_prompt?: string
  asset_ids?: string[]
}

export type Storyboard = {
  title?: string
  logline?: string
  shots: StoryboardShot[]
  assets?: {
    id: string
    name?: string
    description?: string
    search_queries?: string[]
    image_prompt?: string
  }[]
  continuity_bible?: {
    name?: string
    kind?: string
    description?: string
  }[]
}

export type AiPlan = {
  inputs?: Record<string, string | number>
  ideas?: Idea[]
  ideas_source?: Record<string, unknown> | null
  selected_idea_id?: string
  storyboard?: Storyboard | null
  storyboard_source?: Record<string, unknown> | null
}

export type CreateProjectInput = {
  name: string
  workflow: Workflow
  shot_count: number
  video_mode: VideoMode
}

export type BridgeApi = {
  bootstrap: () => Promise<{
    projects: Project[]
    settings: SettingsState
    currentProject: Project | null
    job: Job | null
    production: ProductionProjectState | null
    outputs: OutputFile[]
    catalog: Catalog
    connection: ConnectionState
  }>
  get_snapshot: () => Promise<Snapshot>
  open_project: (folder: string) => Promise<Snapshot>
  create_project: (
    name: string,
    workflow: Workflow,
    shot_count: number,
    video_mode: VideoMode,
  ) => Promise<Snapshot>
  delete_project: (folder: string) => Promise<Snapshot>
  save_project: (job: Job) => Promise<{ saved: boolean }>
  select_images: () => Promise<string[]>
  media_url: (filePath: string) => Promise<string>
  open_project_folder: () => Promise<void>
  save_settings: (serverUrl: string, clientKey?: string) => Promise<SettingsState>
  check_connection: () => Promise<ConnectionState & { catalog: Catalog }>
  get_catalog_options: (
    workflow: Workflow,
    videoMode: VideoMode,
  ) => Promise<{ models: string[]; rules: Record<string, unknown>[] }>
  run_project: () => Promise<unknown>
  resume_project: () => Promise<unknown>
  run_shot: (shotIndex: number) => Promise<unknown>
  resume_shot: (shotIndex: number) => Promise<unknown>
  get_ai_plan: () => Promise<AiPlan>
  save_ai_plan: (state: AiPlan) => Promise<{ saved: boolean }>
  generate_ideas: (payload: Record<string, unknown>) => Promise<{ ideas?: Idea[] }>
  generate_storyboard: (payload: Record<string, unknown>) => Promise<Storyboard>
  export_storyboard: (
    title: string,
    storyboard: Storyboard,
    settings: Record<string, unknown>,
  ) => Promise<Snapshot>
  save_production_inputs: (
    folder: string,
    inputs: ProductionInputs,
  ) => Promise<ProductionProjectState>
  approve_production_stage: (
    folder: string,
    stageId: ProductionStageId,
  ) => Promise<ProductionProjectState>
  import_production_references: (
    folder: string,
  ) => Promise<ProductionReference[]>
  sync_production_references: (
    folder: string,
  ) => Promise<ProductionProjectState>
  remove_production_reference: (
    folder: string,
    referenceId: string,
  ) => Promise<ProductionProjectState>
  analyze_production_references: (
    folder: string,
    referenceIds?: string[],
    force?: boolean,
  ) => Promise<ProductionProjectState>
  build_manual_reference_prompt: (folder: string) => Promise<{
    prompt: string
    references: { id: string; name: string; path: string }[]
  }>
  import_manual_reference_analysis: (
    folder: string,
    text: string,
  ) => Promise<ProductionProjectState>
  synthesize_production_references: (
    folder: string,
  ) => Promise<ProductionProjectState>
  set_production_reference_priorities: (
    folder: string,
    priorities: Record<'character' | 'environment' | 'visual_style', string[]>,
  ) => Promise<ProductionProjectState>
  approve_production_reference_analysis: (
    folder: string,
  ) => Promise<ProductionProjectState>
  generate_production_bible: (
    folder: string,
    documentId: 'characters' | 'environments' | 'visual_style',
  ) => Promise<ProductionProjectState>
  regenerate_production_bible_item: (
    folder: string,
    documentId: 'characters' | 'environments',
    itemId: string,
  ) => Promise<{ item: Record<string, unknown>; usage: Record<string, number> }>
  save_production_bible: (
    folder: string,
    documentId: 'characters' | 'environments' | 'visual_style',
    content: Record<string, unknown>,
    note?: string,
  ) => Promise<ProductionProjectState>
  submit_production_bibles_for_approval: (
    folder: string,
  ) => Promise<ProductionProjectState>
  approve_production_bible: (
    folder: string,
    documentId: 'characters' | 'environments' | 'visual_style',
  ) => Promise<ProductionProjectState>
  restore_production_bible_version: (
    folder: string,
    documentId: 'characters' | 'environments' | 'visual_style',
    versionId: string,
  ) => Promise<ProductionProjectState>
  generate_production_concepts: (
    folder: string,
    conceptCount?: number,
  ) => Promise<ProductionProjectState>
  select_production_concept: (
    folder: string,
    conceptId: string,
  ) => Promise<ProductionProjectState>
  generate_production_script: (folder: string) => Promise<ProductionProjectState>
  optimize_production_script: (
    folder: string,
  ) => Promise<{ sections: ProductionScriptSection[] }>
  save_production_script: (
    folder: string,
    sections: ProductionScriptSection[],
    source?: 'ai' | 'manual',
    note?: string,
  ) => Promise<ProductionProjectState>
  set_production_script_target_duration: (
    folder: string,
    targetDuration: string,
  ) => Promise<ProductionProjectState>
  edit_production_script_section: (payload: {
    folder: string
    sections: ProductionScriptSection[]
    target_section_id: string
    operation: ProductionScriptEditOperation
    custom_instruction?: string
    selected_text?: string
  }) => Promise<{ replacement: string }>
  submit_production_script_for_approval: (
    folder: string,
  ) => Promise<ProductionProjectState>
  approve_production_script: (folder: string) => Promise<ProductionProjectState>
  get_production_script_version: (
    folder: string,
    versionId: string,
  ) => Promise<{ version: ProductionScriptVersion; sections: ProductionScriptSection[] }>
  compare_production_script_versions: (
    folder: string,
    leftVersionId: string,
    rightVersionId: string,
  ) => Promise<{
    left: { version: ProductionScriptVersion; sections: ProductionScriptSection[] }
    right: { version: ProductionScriptVersion; sections: ProductionScriptSection[] }
  }>
  restore_production_script_version: (
    folder: string,
    versionId: string,
  ) => Promise<ProductionProjectState>
  generate_production_shot_plan: (
    folder: string,
    mode?: 'replace' | 'append',
  ) => Promise<ProductionProjectState>
  regenerate_production_shot: (
    folder: string,
    sceneId: string,
    shotId: string,
  ) => Promise<ProductionProjectState>
  add_production_scene: (folder: string, title?: string) => Promise<ProductionProjectState>
  update_production_scene: (
    folder: string,
    sceneId: string,
    patch: Partial<Pick<ProductionScene, 'title' | 'summary' | 'script_section_id'>>,
  ) => Promise<ProductionProjectState>
  delete_production_scene: (folder: string, sceneId: string) => Promise<ProductionProjectState>
  move_production_scene: (
    folder: string,
    sceneId: string,
    targetIndex: number,
  ) => Promise<ProductionProjectState>
  duplicate_production_scene: (
    folder: string,
    sceneId: string,
  ) => Promise<ProductionProjectState>
  add_production_shot: (
    folder: string,
    sceneId: string,
    afterShotId?: string,
  ) => Promise<ProductionProjectState>
  update_production_shot: (
    folder: string,
    shotId: string,
    patch: Partial<ProductionShot>,
  ) => Promise<ProductionProjectState>
  delete_production_shot: (folder: string, shotId: string) => Promise<ProductionProjectState>
  move_production_shot: (
    folder: string,
    shotId: string,
    targetSceneId: string,
    targetIndex: number,
  ) => Promise<ProductionProjectState>
  duplicate_production_shot: (
    folder: string,
    shotId: string,
  ) => Promise<ProductionProjectState>
  restore_production_shot_version: (
    folder: string,
    shotId: string,
    versionId: string,
  ) => Promise<ProductionProjectState>
  set_storyboard_image_settings: (
    folder: string,
    settings: Record<string, unknown>,
  ) => Promise<ProductionProjectState>
  select_storyboard_version: (
    folder: string,
    shotId: string,
    versionId: string,
  ) => Promise<ProductionProjectState>
  generate_storyboard_image: (folder: string, shotId: string) => Promise<ProductionProjectState>
  import_storyboard_image: (folder: string, shotId: string) => Promise<ProductionProjectState>
  use_storyboard_as_start: (
    folder: string,
    shotId: string,
    versionId: string,
  ) => Promise<ProductionProjectState>
  update_production_asset: (
    folder: string,
    shotId: string,
    patch: Record<string, unknown>,
  ) => Promise<ProductionProjectState>
  import_production_asset_image: (
    folder: string,
    shotId: string,
    kind: 'start_frame' | 'end_frame' | 'character_refs' | 'environment_refs',
  ) => Promise<ProductionProjectState>
  set_video_generation_settings: (
    folder: string,
    concurrency?: number,
    model?: string,
    settings?: Record<string, unknown>,
  ) => Promise<ProductionProjectState>
  generate_production_videos: (
    folder: string,
    shotIds?: string[],
  ) => Promise<ProductionProjectState>
  cancel_production_video: (folder: string, shotId: string) => Promise<ProductionProjectState>
  sync_production_videos: (folder: string) => Promise<{
    production: ProductionProjectState
    synced: number
    still_running: string[]
    failed: { shot_id: string; reason: string }[]
  }>
  list_voice_options: () => Promise<Record<string, unknown>>
  save_voice_settings: (
    folder: string,
    patch: Record<string, unknown>,
  ) => Promise<ProductionProjectState>
  prepare_voice_segments: (folder: string) => Promise<ProductionProjectState>
  generate_voice_segment: (
    folder: string,
    segmentId: string,
  ) => Promise<ProductionProjectState>
  import_audio_asset: (folder: string, kind: 'music' | 'sfx') => Promise<ProductionProjectState>
  remove_audio_asset: (
    folder: string,
    kind: 'music' | 'sfx',
    assetId: string,
  ) => Promise<ProductionProjectState>
  build_production_timeline: (folder: string) => Promise<ProductionProjectState>
  generate_production_subtitles: (
    folder: string,
    source?: string,
  ) => Promise<ProductionProjectState>
  update_production_subtitles: (
    folder: string,
    subtitles?: Record<string, unknown>[] | null,
    srt?: string | null,
  ) => Promise<ProductionProjectState>
  export_production_bundle: (
    folder: string,
    outputName?: string,
  ) => Promise<ProductionProjectState>
  verify_production_export: (
    folder: string,
    destination: string,
  ) => Promise<Record<string, unknown>>
}

declare global {
  interface Window {
    pywebview?: {
      api: BridgeApi
    }
  }
}
