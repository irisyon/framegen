const DEFAULT = 'http://localhost:8765'

export const getServerUrl = () =>
  (localStorage.getItem('pipeline_server_url') || DEFAULT).replace(/\/$/, '')

export const setServerUrl = (url) =>
  localStorage.setItem('pipeline_server_url', url.replace(/\/$/, ''))
