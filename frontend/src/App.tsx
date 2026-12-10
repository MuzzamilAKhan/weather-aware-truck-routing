import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Container,
  Stack,
  Typography,
} from '@mui/material'

import LocalShippingOutlinedIcon from '@mui/icons-material/LocalShippingOutlined'

import { useQuery } from '@tanstack/react-query'

import { getHealth } from './api/health'

export default function App() {
  const health = useQuery({
    queryKey: ['system-health'],

    queryFn: ({ signal }) => getHealth(signal),
  })

  const isHealthy = health.data?.status === 'healthy'

  return (
    <Box sx={{ minHeight: '100vh' }}>
      <Box
        component="header"
        sx={{
          bgcolor: 'background.paper',
          borderBottom: 1,
          borderColor: 'divider',
          py: 2,
        }}
      >
        <Container maxWidth="xl">
          <Stack
            direction="row"
            alignItems="center"
            spacing={1.5}
          >
            <Box
              sx={{
                bgcolor: 'primary.main',
                color: 'primary.contrastText',
                borderRadius: 2,
                width: 44,
                height: 44,
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <LocalShippingOutlinedIcon />
            </Box>

            <Box>
              <Typography variant="h6">
                WeatherRoute AI
              </Typography>

              <Typography
                variant="caption"
                color="text.secondary"
              >
                Weather-Aware Truck Routing
              </Typography>
            </Box>
          </Stack>
        </Container>
      </Box>

      <Container
        component="main"
        maxWidth="lg"
        sx={{ py: { xs: 4, md: 6 } }}
      >
        <Stack spacing={3}>
          <Box>
            <Typography variant="h4" component="h1">
              Trip Planner
            </Typography>

            <Typography
              color="text.secondary"
              sx={{ mt: 1 }}
            >
              Plan truck journeys using weather forecasts,
              route conditions and vehicle load.
            </Typography>
          </Box>

          <Card>
            <CardContent sx={{ p: 3 }}>
              <Stack spacing={2}>
                <Typography variant="h6">
                  System connectivity
                </Typography>

                {health.isPending && (
                  <Stack
                    direction="row"
                    alignItems="center"
                    spacing={2}
                  >
                    <CircularProgress size={22} />

                    <Typography>
                      Connecting to backend...
                    </Typography>
                  </Stack>
                )}

                {health.isError && (
                  <Alert severity="error">
                    Backend unavailable. Verify that the
                    Django API is running.
                  </Alert>
                )}

                {health.isSuccess && isHealthy && (
                  <Stack spacing={1.5}>
                    <Box>
                      <Chip
                        label="Backend connected"
                        color="success"
                        size="small"
                      />
                    </Box>

                    <Typography variant="body2">
                      Service: {health.data.service}
                    </Typography>

                    <Typography variant="body2">
                      API version: {health.data.version}
                    </Typography>
                  </Stack>
                )}

                {health.isSuccess && !isHealthy && (
                  <Alert severity="warning">
                    Backend returned an unexpected status.
                  </Alert>
                )}

                <Box>
                  <Button
                    variant="outlined"
                    disabled={health.isFetching}
                    onClick={() => {
                      void health.refetch()
                    }}
                  >
                    Check connection
                  </Button>
                </Box>
              </Stack>
            </CardContent>
          </Card>

          <Alert severity="info">
            Route planning and weather analysis modules
            are currently under development.
          </Alert>
        </Stack>
      </Container>
    </Box>
  )
}