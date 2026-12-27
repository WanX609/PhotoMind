// PhotoMind view API 2 • authoring only, no imports or dependencies at runtime.
// A synchronous function called with a fresh snapshot. Intermediate ticks may
// coalesce. The worker is destroyed when its tab leaves the foreground.
export type Render = (state: Snapshot) => Status | Workspace

// Editor views with document.read. No file, layer names, pixels or actions.
export interface EditorState {
  locale: string
  document: {
    width: number
    height: number
    ppi: number
    layers: number
    version: number // 1-based position in the history
    versions: number
    dirty: boolean
  }
}
export type EditorRender = (state: EditorState) => Status
// editor.panel: the host owns the disclosure, title, icons and drawing actions.
export type PanelRender = (state: EditorState) => {
  rows: { label: string, value: string }[] // at most eight, plain text only
}

// settings.shortcuts (desktop 0.16+), separate from the live render callback.
export interface ShortcutCommand {
  id: string
  label: string
  section: string
  defaults: string[]
}

type ShortcutState = {
  locale?: string // Host UI language since 0.18.0. Command IDs remain stable.
  commands: ShortcutCommand[]
  values: Record<string, string> // overrides only, '' unbinds
}
export type ShortcutRender = {
  (state: ShortcutState & {query: string, modified: boolean}): {ids: string[]}
  (state: ShortcutState & {edit: {id: string, key: string | null}}): {conflicts: string[]}
}

export interface Snapshot {
  locale?: string // Use for view labels only. Never translate document names.
  live: {
    connected: boolean
    saved: boolean
    writable: boolean
    stopping: boolean
    stopped: boolean
    // A pending stop lost its connection before acknowledgement.
    stopUnconfirmed?: boolean
    failed: boolean
  }
  frame: {
    visible: boolean
    saved: boolean
    current: boolean
    count: number
    // Only with live.layers. Older senders may give just the layer name.
    layer?: string
    layers?: Layer[] | null
  }
  paused: boolean
  behind: boolean
  more: boolean
}

export interface Layer {
  name: string
  count: number
  active: boolean
  depth: number
  group: boolean
  locked: boolean
  visible: boolean
}

export interface Status { text: string } // live.status or editor.status, up to 60 characters

export interface Workspace {
  layout: 'editor'
  panel: {
    title: string
    rows: Row[] // up to 256
    footer?: string
  }
  actions: Action[] // empty for community views
  // Only honored with project.open.
  badge?: string
  hint?: string
  transport?: boolean
}

type Icon = 'folder' | 'lock' | 'eye' | 'off' | 'copy' | 'pen' | 'file' | 'layers'
export interface Row {
  text: string
  icon?: Icon
  detail?: string
  depth?: number
  group?: boolean
  muted?: boolean
  selected?: boolean
  lock?: boolean
}

// Publisher grants only. Commands never run without a user click.
export interface Action {
  command: 'project.open' | 'project.copy' | 'live.stop'
  label: string
  title?: string
  icon?: Icon | 'stop'
  compact?: boolean
  primary?: boolean
  disabled?: boolean
  replace?: boolean
}
