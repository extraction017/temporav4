# TEMPORA Frontend

React 19 + Vite frontend for the TEMPORA intelligent calendar system.

## 🚀 Quick Start

```powershell
# Install dependencies
npm install

# Start development server
npm run dev

# Access at http://localhost:5173
```

## 🏗️ Tech Stack

- **React 19** - UI library with hooks
- **Vite 7.x** - Fast build tool and dev server
- **FullCalendar 6.x** - Interactive calendar component
- **Chart.js** - Data visualization for analytics
- **Axios** - HTTP client for API calls
- **React Hot Toast** - Notification system

## 📁 Project Structure

```
src/
├── App.jsx                      # Root component
├── Calendar.jsx                 # Main calendar (1,100+ lines)
├── main.jsx                     # Entry point
│
├── components/
│   ├── Analytics.jsx            # Unified analytics dashboard
│   ├── HealthScore.jsx          # Health score display
│   ├── ProductivityScore.jsx    # Productivity score display
│   ├── TemplateLibrary.jsx      # Event template management
│   ├── TestDataGenerator.jsx    # Dev tool for test data
│   ├── OptimizationPreview.jsx  # Before/after preview
│   ├── EventSearch.jsx          # Event search interface
│   ├── EditEventModal.jsx       # Event editor
│   ├── EditScopeDialog.jsx      # Recurring edit scope
│   ├── EventForms/              # Event creation forms
│   └── [20+ components]
│
└── styles/                      # Component-specific CSS
```

## 🎨 Key Components

### Calendar.jsx
Main calendar component with event management:
- FullCalendar integration (week/month views)
- Drag-and-drop event editing
- Context menu for quick actions
- Event creation forms (Fixed, Recurring, Floating)
- Real-time updates via API

### Analytics.jsx
Unified analytics dashboard with 4 tabs:
1. **Weekly Statistics** - Category breakdown and time allocation
2. **Trends & Goals** - Historical performance tracking
3. **Insights** - Personalized patterns and recommendations
4. **Recommendations** - Actionable schedule improvements

### TemplateLibrary.jsx
Event template management:
- Create templates from existing events
- Quick-apply templates
- Template search and suggestions
- Usage tracking

### EventForms/
Separate forms for each event type:
- `FixedEventForm.jsx` - Time-specific events
- `RecurringEventForm.jsx` - Repeating tasks
- `FloatingEventForm.jsx` - Flexible tasks with deadlines

## ⚙️ Configuration

### API Endpoint
Configure backend URL in `Calendar.jsx`:
```javascript
const API_BASE_URL = "http://localhost:5000";
```

### Vite Config
See `vite.config.js` for build configuration:
- Port: 5173 (fallback: 5174)
- CORS proxy configuration
- Fast refresh enabled

## 🎨 Styling

- **Dark Theme** - Primary design with blue-green accents (#5ba3b7)
- **CSS Modules** - Component-scoped styles
- **Responsive** - Mobile-friendly layouts (in progress)
- **Custom Scrollbars** - Styled for dark theme
- **Hover Effects** - Interactive feedback throughout

## 🔧 Available Scripts

```powershell
# Development server with HMR
npm run dev

# Production build
npm run build

# Preview production build
npm run preview

# Lint code
npm run lint
```

## 📦 Dependencies

**Core:**
- react (^19.0.0)
- react-dom (^19.0.0)

**UI/Calendar:**
- @fullcalendar/react (^6.1.15)
- @fullcalendar/daygrid
- @fullcalendar/timegrid
- @fullcalendar/interaction

**Charts:**
- chart.js (^4.4.7)
- react-chartjs-2 (^5.3.0)
- chartjs-chart-radar (^1.0.1)

**Utilities:**
- axios (^1.7.9)
- react-hot-toast (^2.4.1)

## 🐛 Development

### Hot Module Replacement
Vite provides instant HMR - changes appear immediately without full reload.

### Browser DevTools
React DevTools extension recommended for component inspection.

### API Testing
Backend must be running on `localhost:5000` for frontend to function.

## 📚 Related Documentation

- [Main README](../README.md) - Project overview and features
- [Backend Setup](../backend/SETUP_GUIDE.md) - API setup instructions
- [Architecture](../ARCHITECTURE.md) - System design details

---

**Part of the TEMPORA Intelligent Calendar System**  
© 2026 TEMPORA Project

See [../README.md](../README.md) for complete project documentation.
