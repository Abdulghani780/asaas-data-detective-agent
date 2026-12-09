# Project Rebuild Plan - ASAAS Skills Integration

## Objective
Complete rebuild of the Data Detective Agent project using ASAAS skills for backend, frontend, AI integration, UI improvement, and testing.

## Current State Analysis
- Backend: FastAPI with modular structure (detective, llm, sandbox, tools modules)
- Frontend: React + Vite + TypeScript with asaas-ui kit already partially integrated
- Database: SQLite with aiosqlite
- AI: LLM client with OpenRouter support
- Testing: Basic unittest + Playwright E2E

## Rebuild Requirements

### 1. Backend Rebuild (ASAAS Backend Skill)
**Target:** Follow ASAAS backend skill architecture exactly
- [ ] Review and align module structure with ASAAS backend skill
- [ ] Ensure router.py, schemas.py, service.py, repository.py pattern
- [ ] Implement proper error handling and HTTP responses
- [ ] Add comprehensive API documentation
- [ ] Implement proper dependency injection
- [ ] Add health check endpoints
- [ ] Implement proper logging

### 2. Frontend Rebuild (ASAAS Frontend Skill)
**Target:** Complete React + Vite + TypeScript with asaas-ui kit
- [ ] Install and configure asaas-ui kit properly
- [ ] Implement responsive layout (phone-first, 375px/768px/desktop)
- [ ] Add Arabic RTL support with proper dir="rtl"
- [ ] Implement SiteHeader, TabBar, and navigation
- [ ] Create page components with proper structure
- [ ] Implement data fetching with proper error handling
- [ ] Add form validation and error states
- [ ] Implement dark/light theme support

### 3. AI Integration (ASAAS AI Skill)
**Target:** Proper LLM integration following ASAAS AI patterns
- [ ] Implement assistant pattern with tools
- [ ] Add structured output validation
- [ ] Implement proper error handling for LLM calls
- [ ] Add evaluation set for quality measurement
- [ ] Implement rate limiting and budget controls
- [ ] Add streaming support for chat

### 4. UI Improvement (Unslop Skill)
**Target:** Remove AI-generated UI patterns, add professional design
- [ ] Audit current UI for unslop patterns
- [ ] Fix spacing to 4px grid
- [ ] Improve color usage (one accent, quiet chrome)
- [ ] Replace emoji icons with line icons
- [ ] Improve copy (remove hype, add specificity)
- [ ] Fix typography hierarchy
- [ ] Improve layout and responsiveness

### 5. Testing (Playwright Skill)
**Target:** Comprehensive E2E testing
- [ ] Set up Playwright test infrastructure
- [ ] Create test cases for main user flows
- [ ] Test file upload and analysis
- [ ] Test chat functionality
- [ ] Test data cleaning and undo
- [ ] Test export functionality
- [ ] Add visual regression tests

## Implementation Strategy

### Phase 1: Backend Foundation
1. Review current backend against ASAAS backend skill
2. Refactor modules to match ASAAS architecture
3. Add missing endpoints and error handling
4. Implement proper logging and monitoring

### Phase 2: Frontend Foundation
1. Clean install of asaas-ui kit
2. Create proper component structure
3. Implement responsive layout
4. Add proper routing and navigation

### Phase 3: AI Integration
1. Refactor LLM client to follow ASAAS AI patterns
2. Implement assistant pattern with tools
3. Add evaluation and monitoring
4. Implement streaming support

### Phase 4: UI Polish
1. Run unslop audit
2. Fix identified issues
3. Add professional design touches
4. Ensure consistent spacing and typography

### Phase 5: Testing
1. Set up Playwright
2. Create comprehensive test suite
3. Add visual regression tests
4. Implement CI/CD ready tests

## Success Criteria
- Backend follows ASAAS backend skill architecture
- Frontend uses asaas-ui kit with proper RTL support
- AI integration follows ASAAS AI patterns
- UI is professional and free of AI-generated patterns
- Comprehensive E2E test coverage
- All tests passing
- Application fully functional

## Subagent Assignments
1. **Backend Subagent:** Refactor backend to ASAAS backend skill
2. **Frontend Subagent:** Rebuild frontend with asaas-ui kit
3. **AI Subagent:** Implement ASAAS AI patterns
4. **UI Subagent:** Apply unslop improvements
5. **Testing Subagent:** Set up Playwright testing

## Timeline
- Phase 1-2: Backend and Frontend Foundation (parallel)
- Phase 3: AI Integration (after backend)
- Phase 4: UI Polish (after frontend)
- Phase 5: Testing (after all features)
- Final Integration: Merge all components
