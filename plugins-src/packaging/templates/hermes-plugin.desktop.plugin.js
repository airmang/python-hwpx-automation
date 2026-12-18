/**
 * Hermes Desktop half of hwpx-plugin: shows a .hwpx document as pages.
 *
 * Two places, both feature-detected, so an older Desktop simply shows nothing new:
 *  - the preview rail, where a Desktop that has the file preview area lets a plugin
 *    draw a file type the built-in viewer refuses as binary;
 *  - the transcript, for a .hwpx file the hwpx tools produced and the reply delivered.
 *
 * The page HTML comes from this package's own backend route (dashboard/plugin_api.py),
 * which runs the layout preview in the plugin's locked runtime. It is static: scripts
 * are stripped, a Content-Security-Policy blocks script and network, and it is shown
 * in the SDK's sandboxed frame.
 */

import * as sdk from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'
import { jsx } from 'react/jsx-runtime'

const ID = 'hwpx-plugin'
const IS_HWPX = /\.hwpx$/i

/** The file's bytes, from either area's file handle. Null when they cannot be read. */
async function readBytes(file) {
  if (typeof file.read === 'function') {
    const result = await file.read()
    return result.ok ? result.bytes : null
  }
  const url = await file.resolveUrl()
  const comma = url.indexOf(',')
  if (!url.startsWith('data:') || comma < 0 || !url.slice(0, comma).endsWith(';base64')) return null
  return Uint8Array.from(atob(url.slice(comma + 1)), ch => ch.charCodeAt(0))
}

/** The preview is converted by the backend the plugin REST door reaches: the focused
 *  chat's. A file that belongs to another chat is left to the built-in viewer, so a
 *  document never travels to a backend other than its own. */
function ownedByFocusedChat(sessionId) {
  if (!sessionId) return true
  const state = sdk.host?.state
  return [state?.focusedSessionId, state?.focusedStoredSessionId, state?.activeSessionId].some(
    atom => atom?.get?.() === sessionId
  )
}

function HwpxPreview({ ctx, file, sessionId, fallback, height }) {
  const [html, setHtml] = useState(null) // null: loading, '': show the fallback

  useEffect(() => {
    let live = true
    const show = value => live && setHtml(value)

    setHtml(null)
    if (!ownedByFocusedChat(sessionId)) {
      show('')
    } else {
      readBytes(file)
        .then(bytes => {
          if (!bytes) return ''
          const copy = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)
          return ctx
            .rest('/preview', {
              method: 'POST',
              upload: { filename: file.name, contentType: 'application/octet-stream', bytes: copy },
              timeoutMs: 90_000
            })
            .then(answer => (typeof answer?.html === 'string' ? answer.html : ''))
        })
        .then(show, () => show(''))
    }

    return () => {
      live = false
    }
  }, [ctx, file, sessionId])

  if (html === '') return fallback
  if (html === null) {
    return jsx('div', { style: { padding: 12, opacity: 0.6, fontSize: 12 }, children: file.name })
  }

  return jsx(sdk.SandboxedFrame, {
    src: `data:text/html;charset=utf-8,${encodeURIComponent(html)}`,
    title: file.name,
    style: { width: '100%', height, border: 0, background: '#fff' }
  })
}

export default {
  id: ID,
  name: 'HWPX',
  description: 'Shows .hwpx documents as pages in the preview rail and in chat.',
  register(ctx) {
    if (typeof sdk.SandboxedFrame !== 'function' && typeof sdk.SandboxedFrame !== 'object') return

    if (typeof sdk.FILE_PREVIEW_RENDERER_AREA === 'string') {
      ctx.register({
        id: 'file-preview',
        area: sdk.FILE_PREVIEW_RENDERER_AREA,
        data: {
          extensions: ['hwpx'],
          render: ({ file, fallback }) =>
            jsx(HwpxPreview, { ctx, file, sessionId: file.sessionId, fallback, height: '100%' })
        }
      })
    }

    if (typeof sdk.TOOL_MEDIA_RENDERER_AREA === 'string') {
      ctx.register({
        id: 'tool-media',
        area: sdk.TOOL_MEDIA_RENDERER_AREA,
        data: {
          tools: ['mcp__hwpx__*'],
          render: ({ file, sessionId, fallback }) =>
            IS_HWPX.test(file.name)
              ? jsx(HwpxPreview, { ctx, file, sessionId, fallback, height: 480 })
              : fallback
        }
      })
    }
  }
}
