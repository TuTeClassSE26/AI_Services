pipeline {
    agent any

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
        timestamps()
        buildDiscarder(
            logRotator(
                numToKeepStr: '20'
            )
        )
    }

    environment {
        APP_NAME = 'tuteclass-ai-services'
    }

    stages {
        stage('Checkout') {
            steps {
                deleteDir()

                script {
                    def scmVars = checkout scm

                    env.CURRENT_BRANCH = (
                        scmVars.GIT_BRANCH ?: 'unknown'
                    ).replaceFirst('^origin/', '')

                    env.GIT_COMMIT_SHORT = sh(
                        script: 'git rev-parse --short=12 HEAD',
                        returnStdout: true
                    ).trim()

                    env.TEST_IMAGE = "${env.APP_NAME}-test:${env.GIT_COMMIT_SHORT}"
                    env.API_IMAGE = "${env.APP_NAME}-api:${env.GIT_COMMIT_SHORT}"
                    env.WORKER_IMAGE = "${env.APP_NAME}-worker:${env.GIT_COMMIT_SHORT}"
                }

                echo "Branch : ${env.CURRENT_BRANCH}"
                echo "Commit : ${env.GIT_COMMIT_SHORT}"
            }
        }

        stage('Preflight') {
            steps {
                sh '''
                    set -eu

                    echo "======================================"
                    echo "Environment Check"
                    echo "======================================"

                    whoami
                    git --version
                    docker --version
                    docker info > /dev/null

                    echo "Docker Engine accessible."
                '''
            }
        }

        stage('Build CI Image') {
            steps {
                sh '''
                    set -eu

                    # Dockerfile.api installs the lightweight dev tools used below.
                    # The workspace is mounted at test time so CI checks the exact
                    # commit Jenkins checked out, not the source copied into the image.
                    docker build \
                        --file Dockerfile.api \
                        --tag "${TEST_IMAGE}" \
                        .
                '''
            }
        }

        stage('Quality Gates') {
            steps {
                sh '''
                    set -eu

                    rm -rf test-results
                    mkdir -p test-results

                    docker run \
                        --rm \
                        -v "${WORKSPACE}:/workspace" \
                        -w /workspace \
                        "${TEST_IMAGE}" \
                        sh -c '
                            python -m ruff check app tests &&
                            python -m black --check app tests &&
                            python -m pytest \
                                tests/unit \
                                --junitxml=test-results/ai-services-tests.xml
                        '
                '''
            }

            post {
                always {
                    junit(
                        testResults: 'test-results/*.xml',
                        allowEmptyResults: true,
                        keepLongStdio: true
                    )
                }
            }
        }

        stage('Build Images') {
            steps {
                sh '''
                    set -eu

                    docker build \
                        --file Dockerfile.api \
                        --tag "${API_IMAGE}" \
                        .

                    docker build \
                        --file Dockerfile.worker \
                        --tag "${WORKER_IMAGE}" \
                        .

                    echo "API image    : ${API_IMAGE}"
                    echo "Worker image : ${WORKER_IMAGE}"
                '''
            }
        }
    }

    post {
        success {
            echo "======================================"
            echo "AI SERVICES CI SUCCESS"
            echo "======================================"
            echo "Branch       : ${env.CURRENT_BRANCH}"
            echo "Commit       : ${env.GIT_COMMIT_SHORT}"
            echo "API image    : ${env.API_IMAGE}"
            echo "Worker image : ${env.WORKER_IMAGE}"
        }

        failure {
            echo "======================================"
            echo "AI SERVICES CI FAILED"
            echo "======================================"
            echo "Check the failed stage and Test Results."
        }

        always {
            sh '''
                set +e

                echo "Cleaning temporary Docker images..."

                if [ -n "${TEST_IMAGE:-}" ]; then
                    docker image rm "${TEST_IMAGE}" 2>/dev/null || true
                fi

                if [ -n "${API_IMAGE:-}" ]; then
                    docker image rm "${API_IMAGE}" 2>/dev/null || true
                fi

                if [ -n "${WORKER_IMAGE:-}" ]; then
                    docker image rm "${WORKER_IMAGE}" 2>/dev/null || true
                fi
            '''
        }
    }
}
