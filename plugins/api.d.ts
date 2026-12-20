// PhotoMind view API 2 • authoring only, no imports or dependencies at runtime.
// A synchronous function called with a fresh snapshot. Intermediate ticks may
// coalesce. The worker is destroyed when the watch tab leaves the foreground.
export type Render = (state: Snapshot) => Status | Workspace

export interface Snapshot {
  live: {
    connected: boolean
    saved: boolean
    writable: boolean
    stopping: boolean
    stopped: boolean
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

export interface Status { text: string } // live.status, up to 60 characters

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
