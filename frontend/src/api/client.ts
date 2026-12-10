import axios from 'axios'

export const apiClient = axios.create({
  baseURL: '/api/v1/',
  timeout: 60000,

  headers: {
    Accept: 'application/json',
    'Content-Type': 'application/json',
  },
})