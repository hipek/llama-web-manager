declare global {
  // Required by React 19's act() in test environments
  var IS_REACT_ACT_ENVIRONMENT: boolean
}

export {}