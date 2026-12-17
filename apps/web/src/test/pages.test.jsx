import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { ImpactPage, NotFoundPage, PrivacyPage } from '../pages/Info'

const at = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)

describe('content pages', () => {
  it('404 links home', () => {
    at(<NotFoundPage />)
    expect(screen.getByRole('heading', { name: /rolled away/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /back to home/i })).toHaveAttribute('href', '/')
  })

  it('Impact shows no numbers when the API is not connected', () => {
    at(<ImpactPage />)
    expect(screen.getByText(/not connected to the Panta Mitra server/i)).toBeInTheDocument()
    expect(screen.queryByText(/Lots rescued/)).not.toBeInTheDocument()
  })

  it('Privacy has one h1', () => {
    at(<PrivacyPage />)
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })
})
