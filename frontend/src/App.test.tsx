import '@testing-library/jest-dom/vitest'

import {
  cleanup,
  render,
  screen,
} from '@testing-library/react'

import {
  afterEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

import {
  QueryClient,
  QueryClientProvider,
} from '@tanstack/react-query'

import App from './App'
import { getHealth } from './api/health'

vi.mock('./api/health', () => ({
  getHealth: vi.fn(),
}))

function renderApp() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
    },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})

describe('WeatherRoute application', () => {
  it('renders the application heading', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      status: 'healthy',
      service: 'weatherroute-api',
      version: '1.0.0',
    })

    renderApp()

    expect(
      screen.getByRole('heading', {
        name: 'Trip Planner',
      }),
    ).toBeInTheDocument()

    await screen.findByText('Backend connected')
  })

  it('displays a successful backend connection', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      status: 'healthy',
      service: 'weatherroute-api',
      version: '1.0.0',
    })

    renderApp()

    expect(
      await screen.findByText('Backend connected'),
    ).toBeInTheDocument()

    expect(
      screen.getByText('Service: weatherroute-api'),
    ).toBeInTheDocument()

    expect(
      screen.getByText('API version: 1.0.0'),
    ).toBeInTheDocument()
  })

  it('handles backend connection failures', async () => {
    vi.mocked(getHealth).mockRejectedValue(
      new Error('Network unavailable'),
    )

    renderApp()

    expect(
      await screen.findByText(
        /Backend unavailable/,
      ),
    ).toBeInTheDocument()
  })

  it('handles unexpected backend status', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      status: 'degraded',
      service: 'weatherroute-api',
      version: '1.0.0',
    })

    renderApp()

    expect(
      await screen.findByText(
        'Backend returned an unexpected status.',
      ),
    ).toBeInTheDocument()
  })
})